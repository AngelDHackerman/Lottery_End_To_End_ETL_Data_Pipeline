import logging
import os
import re
import urllib.parse
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from loteria.common.aws_secrets import get_scrape_do_token
from loteria.common.metrics import record_scraper_no_response, record_scraper_status
from loteria.common.s3_utils import check_if_sorteo_exists, upload_to_s3

# -----------------------
# Config
# -----------------------
# NOTE: no logging.basicConfig here — the JSON root handler is installed by
# configure_logging() from the entry point (lambda_handler). This module just logs to a
# named logger and lets records propagate.
logger = logging.getLogger(__name__)
# PR-062: the bucket comes from the Lambda's environment (terraform/modules/etl-lambda sets
# PARTITIONED_BUCKET), not from where the token is: a bucket name is not a secret. Unset or
# empty fails the import, so the Lambda errors at init instead of writing to a bucket named "".
partitioned_bucket = os.environ.get("PARTITIONED_BUCKET", "")
if not partitioned_bucket:
    raise RuntimeError(
        "PARTITIONED_BUCKET is not set. Terraform sets it on the extractor Lambda "
        "(terraform/modules/etl-lambda); set it by hand to run the extractor elsewhere."
    )
SCRAPE_DO_TOKEN = get_scrape_do_token()
# PR-051: HTTPS, because the token is a query parameter. This was http:// from the first
# commit, which sent the token in cleartext on every request. The canary re-declares this
# URL, and test_the_token_travels_encrypted guards both copies.
BASE_PROXY_URL = "https://api.scrape.do/"

# PR-031.2 — the proxy profile that still gets through Cloudflare.
#
# This block has now been rewritten twice by the same class of outage, in opposite
# directions, which is the point worth remembering: the profile is a live negotiation with
# someone else's bot defence, not a constant. Do not treat any line here as settled.
#
# 2026-08-20: plain requests started coming back `502 ROTATION_FAILED / "cannot connect
# target url"` after ~57 s. PR-031.1 fixed it by adding render + super + GT together; every
# proper subset was tested and failed, render included.
#
# 2026-09-24: the exact same 502, at the exact same ~57.5 s — and this time `render=true`
# was the CAUSE. Eight consecutive failures with the PR-031.1 profile (2 in production,
# 6 probing by hand, byte-identical bodies), then `geoCode=GT&super=true` with render
# DROPPED answered 200 in 9.7 s on the first attempt. The site stopped needing the headless
# browser and Cloudflare stopped letting it through; scrape.do's own error text
# ("You're already using super=true and render=true") confirms it had nothing left to
# escalate to. Verified against the live sorteo 415 page: 1608 prize lines, header and all
# six locators intact, so this is a proxy-path change only.
#
# What has held across BOTH incidents: geoCode=GT and super=true. GT is residential-only,
# so super is not optional, and no other country has ever worked. Those two are the floor.
#
# Cost: 10 credits per request without render, 25 with it, on a 1000/month plan.
# extract_lottery_data() makes two proxied calls, so a run went from ~50 to ~20 credits.
# Failed requests are NOT charged — a full quota counter therefore proves nothing about
# whether the pipeline ran.
#
# All three are environment-overridable precisely because this keeps moving: if the site
# swings back, SCRAPE_RENDER=true restores the PR-031.1 profile without a deploy. Change
# the default here and in terraform/modules/etl-lambda/variables.tf together — and in
# tests/integration/test_scraper_contract.py, which re-declares them and is guarded by
# test_proxy_profile_matches_the_extractor.
GEO_CODE = os.environ.get("SCRAPE_GEO_CODE", "GT")  # Guatemala; residential only
# Default flipped to false on 2026-09-24 — see above. This is the parameter that broke.
PROXY_RENDER = os.environ.get("SCRAPE_RENDER", "false").lower() == "true"
PROXY_SUPER = os.environ.get("SCRAPE_SUPER", "true").lower() == "true"

# Was 25 s, which sat BELOW scrape.do's own ~57 s give-up. Production therefore never saw
# the real 502 — only a requests.ReadTimeout — which is why the logs named the wrong cause
# for two weeks. 60 s lets the actual proxy error surface. A success takes ~10 s on the
# PR-031.2 profile (~5-6 s on the rendered one), so this ceiling is only ever reached on
# failure, and one failure still fits inside the Lambda's 120 s timeout with room for the
# second call.
PROXY_TIMEOUT = int(os.environ.get("SCRAPE_TIMEOUT", "60"))

# The prize list moved (see extract_lottery_data). Named here so the PR-031 canary can
# assert the same literal.
PRIZE_LIST_SELECTOR = "div.lista-premios-columnas"

# A real sorteo page carries hundreds of prize lines; 10 is a floor chosen to be far below
# any legitimate page and far above the zero a wrong container yields.
MIN_PRIZE_LINES = 10
# -----------------------


# PR-047 — named errors for a non-200 proxy answer. This used to be a bare ValueError,
# which is also what every parsing failure below raises, so the state machine could not
# tell "scrape.do had a bad minute" from "the site changed its markup" and retried
# neither: the 2026-09-24 run died on its first 502.
#
# Step Functions matches a Lambda failure on the exception's CLASS NAME (the Lambda
# errorType), never on its base classes, so the split has to be two distinct names:
# only ProxyRetryableError is listed in RunExtractorLambda's ErrorEquals. Rename it and
# nothing fails — the retry just stops engaging, which test_retryable_error_is_in_the_asl
# exists to catch.
class ProxyHTTPError(Exception):
    """scrape.do answered non-200 with a status a second attempt will not change.

    401 (bad token / quota spent), 400, 404 and friends: retrying them only delays the
    alert. Deliberately NOT a ValueError subclass, so no ``except ValueError`` aimed at a
    parsing failure can swallow it.
    """

    def __init__(self, status_code: int, target_url: str):
        super().__init__(f"❌ Proxy error {status_code} para {target_url}")
        self.status_code = status_code
        self.target_url = target_url


class ProxyRetryableError(ProxyHTTPError):
    """scrape.do answered 429 or 5xx — transient by its own documentation.

    The case this exists for is the ``502 ROTATION_FAILED`` it returns when a rotation
    cannot reach the target ("occasional failures on protected domains", in scrape.do's
    own error text). Failed requests are not charged, so a retry costs credits only when
    it finally succeeds.
    """


def is_retryable_status(status_code: int) -> bool:
    """429 (concurrency/rate limit) and every 5xx; nothing else is worth a second attempt."""
    return status_code == 429 or 500 <= status_code <= 599


def build_proxy_url(target_url: str, token: str = SCRAPE_DO_TOKEN) -> str:
    """Assemble the scrape.do request URL for ``target_url``.

    Split out of fetch_via_proxy so the parameter set can be unit-tested without a network
    call or real credentials — the combination is load-bearing (see GEO_CODE above) and a
    silent edit to it is an outage.
    """
    params = {"url": target_url, "token": token, "geoCode": GEO_CODE}
    if PROXY_RENDER:
        params["render"] = "true"
    if PROXY_SUPER:
        params["super"] = "true"

    return f"{BASE_PROXY_URL}?{urllib.parse.urlencode(params)}"


def _scrubbed(exc: requests.exceptions.RequestException) -> Exception:
    """A copy of ``exc`` with the scrape.do token replaced by ``***`` (PR-051).

    scrape.do takes the token as a query parameter, and a ``ConnectionError`` embeds the URL
    it failed to reach ("Max retries exceeded with url: /?url=...&token=..."). Re-raised
    as-is, that message lands in the Lambda's CloudWatch log and in the Step Functions
    execution history, where anyone with read access to either can lift the token. The
    canary scrubs the same way (tests/integration/test_scraper_contract.py), but turns the
    error into a RuntimeError; this one cannot.

    The CLASS has to survive: RunExtractorLambda's Retry matches the Lambda errorType —
    ``ReadTimeout``, ``ConnectTimeout``, ``ConnectionError`` — so a wrapper class would turn
    off the network-fault retries without failing anything. The caller re-raises with
    ``from None`` for the canary's reason: chaining would print the original message under
    "During handling of the above exception", token and all.
    """
    message = str(exc)
    for form in {SCRAPE_DO_TOKEN, urllib.parse.quote_plus(SCRAPE_DO_TOKEN)} - {""}:
        message = message.replace(form, "***")
    try:
        return type(exc)(message)
    except TypeError:
        # A subclass whose __init__ wants more than a message (requests' JSONDecodeError,
        # which get() never raises). Failing here, inside the except, would chain the
        # unscrubbed original onto the TypeError — the leak this function exists to stop.
        return requests.exceptions.RequestException(message)


def fetch_via_proxy(target_url: str) -> requests.Response:
    """Make a request via scrape.do and leave traces in CloudWatch"""
    proxy_url = build_proxy_url(target_url)

    try:
        resp = requests.get(proxy_url, timeout=PROXY_TIMEOUT)
    except requests.exceptions.RequestException as exc:
        # PR-031.1: emit before re-raising. Without this the timeout path produces NO
        # datapoint at all, which is precisely how the 2026-08-20 outage kept
        # ScrapeDo_Failed green while the pipeline had been dead for two weeks.
        record_scraper_no_response(type(exc).__name__)
        raise _scrubbed(exc) from None

    logger.info(
        "[PROXY] %s -> HTTP %s | Preview: %.300s",
        target_url,
        resp.status_code,
        resp.text.replace("\n", " ")[:300],
    )

    # PR-026: emit the status BEFORE the raise below. Emitting afterwards would only ever
    # record successes — the 401/402/429 responses this metric exists to catch are exactly
    # the ones that never reach a line placed after the raise. record_scraper_status()
    # swallows its own errors, so this cannot turn a good scrape into a failed one.
    record_scraper_status(resp.status_code)

    # dispara alerta temprana si el proxy falla
    if resp.status_code != 200:
        if is_retryable_status(resp.status_code):
            raise ProxyRetryableError(resp.status_code, target_url)
        raise ProxyHTTPError(resp.status_code, target_url)
    return resp


def extract_prize_body(soup: BeautifulSoup) -> str:
    """Return the prize list of a sorteo page as the BODY text of the raw .txt (PR-031.1).

    This used to be inline in ``extract_lottery_data`` as
    ``soup.select("div.card-body div.row")[2]`` — a positional index into someone else's
    markup. The site redesigned the page in August 2026 and that div now holds ~358
    characters of legal boilerplate ("7,920 reintegros de Q100.00 c/u…", "ESTIMADO
    PUBLICO"). Crucially there are STILL exactly three rows, so the old ``len(...) < 3``
    guard passed: the extractor would have written a prize-less raw file and the run would
    have gone green. That is a silent wrong-data failure, the worst kind this pipeline can
    have, and it is why this lives in its own tested function now.

    Page layout as of 2026-08-27:
      ``row[0]`` the ticket search box · ``row[1]`` an empty ``<div id="div_resultado">``,
      filled only when a user searches · ``row[2]`` the boilerplate above · and the prizes
      in their own ``div.lista-premios-columnas`` with ~900 ``div.premio-item`` children.

    Raises ``ValueError`` if the container is missing or does not hold prize-shaped lines.
    """
    prize_container = soup.select_one(PRIZE_LIST_SELECTOR)
    if prize_container is None:
        raise ValueError(
            f"❌ No se pudo encontrar la sección de resultados ({PRIZE_LIST_SELECTOR}). "
            "El sitio probablemente cambió su maquetado otra vez."
        )

    # The rendered markup pads each field with runs of whitespace
    # ("00068        TT        .... 800.00"). Collapsing them keeps the raw .txt
    # comparable with the 110 files already in raw/, which matters for reprocessing.
    # parser.py:89 matches on `\s+` and tolerates either form — this is about keeping the
    # archive homogeneous, not about making the parser work.
    raw_lines = prize_container.get_text(separator="\n").replace("\r", "").split("\n")
    cleaned_lines = [re.sub(r"\s{2,}", " ", line.strip()) for line in raw_lines if line.strip()]
    body_results = "\n".join(cleaned_lines)

    # Having *a* container is not proof it is the right one. A prize line looks like
    # `00046 P .... 700.00`.
    prize_lines = re.findall(r"\d+\s+\w+\s+\.+\s+[\d,]+\.?\d*", body_results)
    if len(prize_lines) < MIN_PRIZE_LINES:
        raise ValueError(
            f"❌ La sección de resultados trae {len(prize_lines)} líneas de premio "
            f"(mínimo {MIN_PRIZE_LINES}). El contenedor {PRIZE_LIST_SELECTOR} existe pero "
            "no contiene la lista de premios — revisar el maquetado del sitio."
        )

    return body_results


def extract_lottery_data(lottery_number=None, output_folder="/tmp"):  # nosec B108
    # 1️⃣ Main Page
    response = fetch_via_proxy("https://loteria.org.gt/site/award")
    soup = BeautifulSoup(response.content, "html.parser")

    # 2. Get the link of the "sorteo" (lastest one, or one in specific)
    if lottery_number:
        logger.info(f"🎯 Extracting data for lottery ID: {lottery_number}")
        sorteo_link = soup.find("a", href=lambda href: href and f"id={lottery_number}" in href)
    else:
        logger.info("🎯 Extracting data for the latest lottery.")
        sorteo_link = soup.select_one(
            "div.container a[href*='id=']"
        )  # first sorteo available, this is the best locator I could find

    if not sorteo_link:
        raise ValueError("❌ No se pudo encontrar el enlace al sorteo.")

    sorteo_url = (
        sorteo_link["href"]
        if sorteo_link["href"].startswith("http")
        else f"https://loteria.org.gt{sorteo_link['href']}"
    )
    selected_lottery_id = parse_qs(urlparse(sorteo_url).query).get("id", [None])[0]
    if not selected_lottery_id:
        raise ValueError("❌ No se pudo extraer el ID del sorteo desde la URL.")

    # 3️⃣ Página específica del sorteo
    response = fetch_via_proxy(sorteo_url)
    soup = BeautifulSoup(response.content, "html.parser")

    # 4. Extrae el encabezado
    header_div = soup.select_one("div.heading_s1.text-center")
    # Normaliza el header para eliminar líneas en blanco y exceso de espacios
    if header_div:
        raw_lines = header_div.get_text(separator="\n").replace("\r", "").split("\n")
        cleaned_lines = [line.strip() for line in raw_lines if line.strip()]
        header_text = " ".join(cleaned_lines)
    else:
        header_text = ""

    header_title = soup.find("h2").text.strip()

    # Extraer el número real del sorteo desde el encabezado
    match_sorteo = re.search(r"SORTEO.*?NO\.?\s+(\d+)", header_title, re.IGNORECASE)
    if not match_sorteo:
        raise ValueError("❌ No se pudo extraer el número del sorteo.")
    numero_sorteo_real = int(match_sorteo.group(1))

    # Limpia el título para usarlo como nombre de archivo
    clean_title = re.sub(r"\s{2,}", " ", header_title.lower()).strip()  # Colapsa espacios múltiples
    header_filename = re.sub(r"[^\w\.]+", "_", clean_title).strip(
        "_"
    )  # Reemplaza con guiones bajos

    # Extraer fecha del sorteo.
    # PR-035.1 B: anchored to dd/mm/yyyy. The old `([\d/]+)` matched any run of digits and
    # slashes, so `01/06/20XX` captured `01/06/20` and filed the draw under `year=20/` —
    # plausible-looking, and registered by the crawler without complaint. Now anything that
    # is not a full date falls through to `year=unknown`, which is greppable.
    fecha_match = re.search(r"FECHA DEL SORTEO:\s*\d{2}/\d{2}/(\d{4})\b", header_text)
    year = int(fecha_match.group(1)) if fecha_match else "unknown"

    # Verificar si ya fue procesado. Note this runs AFTER both proxied fetches (the number
    # and the date only exist on the detail page), so skipping saves no scrape.do credits:
    # it saves the raw/ rewrite and its new object version on a versioned bucket.
    if check_if_sorteo_exists(partitioned_bucket, year, numero_sorteo_real):
        logger.warning(
            f"⚠️ Sorteo {numero_sorteo_real} has already been processed. Canceling extraction."
        )
        return None

    # 5. Extraer el BODY (resultados)
    body_results = extract_prize_body(soup)

    # 6. Guarda el archivo .txt localmente
    os.makedirs(output_folder, exist_ok=True)
    file_name = f"results_raw_lottery_url_id_{selected_lottery_id}_{header_filename}.txt"
    output_path = os.path.join(output_folder, file_name)

    with open(output_path, "w", encoding="utf-8") as file:
        file.write("HEADER\n")
        file.write(header_text + "\n\n")
        file.write("BODY\n")
        if not body_results.startswith("00MIL"):
            file.write("CENTENARES\n")
        file.write(body_results)

    logger.info(f"💾 Data extracted and saved to: {output_path}")

    # 7. Upload to S3
    # Hive-style path — the canonical one, the only input the transformer reads, and since
    # PR-041.2 the only one written. The flat `raw/sorteo_<N>.txt` copy to the simple
    # bucket lived here until then; it was the third write the roadmap's PR-041 prompt
    # missed, because nobody looks for a duplicated path in the extractor.
    s3_key_hive = f"raw/year={year}/sorteo={numero_sorteo_real}/{file_name}"
    upload_to_s3(output_path, partitioned_bucket, s3_key_hive)

    logger.info(
        "Sorteo uploaded",
        extra={
            "sorteo": numero_sorteo_real,
            "partitioned_key": s3_key_hive,
        },
    )
    return output_path
