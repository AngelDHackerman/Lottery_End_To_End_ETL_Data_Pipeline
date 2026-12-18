"""Unit tests for ``loteria.extractor.scraping`` (PR-031.1).

Two things broke the pipeline on 2026-08-20, and both were invisible to the existing suite:

1. **The proxy profile.** loteria.org.gt tightened Cloudflare and the old scrape.do request
   (``geoCode=MX``, no render, no super) stopped connecting entirely. PR-031.1 answered with
   render+super+GT — and PR-031.2 had to drop render again on 2026-09-24, when it became the
   parameter that failed. The profile is a moving target, which is exactly why the URL
   builder is asserted on parameter by parameter.
2. **The prize-list locator.** The site moved the prizes into a new container and left three
   unrelated rows behind, so the old positional selector kept "working" and would have
   written prize-less files. Nothing failed — that is what makes it dangerous.

``scraping.py`` calls ``get_scrape_do_token()`` at MODULE scope, so importing it normally
reaches Secrets Manager, and it reads ``PARTITIONED_BUCKET`` from the environment there too
(PR-062). ``scraping_module`` below patches the first, sets the second and imports under
both, which is the same trick ``tests/conftest.py`` uses for the ``awsglue`` stub.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

requests = pytest.importorskip("requests")
pytest.importorskip("bs4")
from bs4 import BeautifulSoup  # noqa: E402

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sorteo_page_2026_08.html"

FAKE_BUCKET = "test-partitioned-bucket"
FAKE_TOKEN = "test-token-123"


@pytest.fixture(scope="module")
def scraping_module():
    """Import ``loteria.extractor.scraping`` with Secrets Manager patched out.

    The module reads its token and bucket names at import time, so the patch has to wrap the
    import itself, not just the call. Popping any cached copy first matters when another
    test module has already imported it with different fakes.
    """
    sys.modules.pop("loteria.extractor.scraping", None)

    with (
        patch.dict(os.environ, {"PARTITIONED_BUCKET": FAKE_BUCKET}),
        patch("loteria.common.aws_secrets.get_scrape_do_token", return_value=FAKE_TOKEN),
    ):
        module = importlib.import_module("loteria.extractor.scraping")

    yield module

    sys.modules.pop("loteria.extractor.scraping", None)


@pytest.fixture(scope="module")
def sorteo_soup() -> BeautifulSoup:
    return BeautifulSoup(FIXTURE.read_text(encoding="utf-8"), "html.parser")


# ==========================================================================================
# The proxy profile
# ==========================================================================================
class TestTheBucketComesFromTheEnvironment:
    """PR-062: the extractor reads its bucket from ``PARTITIONED_BUCKET`` (Terraform sets it on
    the Lambda), no longer from Secrets Manager."""

    def _import(self, env):
        sys.modules.pop("loteria.extractor.scraping", None)
        try:
            with (
                patch.dict(os.environ, env, clear=False),
                patch("loteria.common.aws_secrets.get_scrape_do_token", return_value=FAKE_TOKEN),
            ):
                return importlib.import_module("loteria.extractor.scraping")
        finally:
            sys.modules.pop("loteria.extractor.scraping", None)

    def test_it_uses_the_env_var(self):
        module = self._import({"PARTITIONED_BUCKET": "some-bucket"})
        assert module.partitioned_bucket == "some-bucket"

    @pytest.mark.parametrize("value", [None, ""])
    def test_an_unset_or_empty_bucket_fails_the_import(self, value, monkeypatch):
        """Failing at import makes the Lambda error at init, before any request to the proxy,
        instead of writing raw files to a bucket named ""."""
        if value is None:
            monkeypatch.delenv("PARTITIONED_BUCKET", raising=False)
            env = {}
        else:
            env = {"PARTITIONED_BUCKET": value}

        with pytest.raises(RuntimeError, match="PARTITIONED_BUCKET"):
            self._import(env)


class TestBuildProxyUrl:
    """All three Cloudflare-bypass parameters must be on every request.

    Tested individually rather than as one string comparison so a failure names the missing
    parameter instead of dumping two near-identical URLs to compare by eye.
    """

    def test_targets_guatemala(self, scraping_module):
        url = scraping_module.build_proxy_url("https://loteria.org.gt/site/award")
        assert "geoCode=GT" in url

    def test_does_not_request_headless_rendering(self, scraping_module):
        """PR-031.2 inverted this assertion, deliberately.

        It used to read ``assert "render=true" in url`` — rendering was PR-031.1's fix. On
        2026-09-24 render became the parameter that FAILED: eight straight 502
        ROTATION_FAILED, while GT+super alone answered 200 first try. Asserting its absence
        is not cosmetic — sending it is a full outage, the same way omitting it was in
        August.
        """
        url = scraping_module.build_proxy_url("https://loteria.org.gt/site/award")
        assert "render" not in url

    def test_rendering_can_be_restored_from_the_environment(self):
        """SCRAPE_RENDER is the lever an incident gets to pull without a deploy.

        The profile has now flipped twice in five weeks, so the override matters more than
        either default. Imported fresh here because the module reads its environment once,
        at import time.
        """
        with patch.dict(os.environ, {"SCRAPE_RENDER": "true", "PARTITIONED_BUCKET": FAKE_BUCKET}):
            sys.modules.pop("loteria.extractor.scraping", None)
            with patch("loteria.common.aws_secrets.get_scrape_do_token", return_value=FAKE_TOKEN):
                module = importlib.import_module("loteria.extractor.scraping")
            try:
                assert "render=true" in module.build_proxy_url("https://loteria.org.gt/x")
            finally:
                sys.modules.pop("loteria.extractor.scraping", None)

    def test_requests_residential_ips(self, scraping_module):
        """Without super=true, geoCode=GT is not even available — GT is residential-only."""
        url = scraping_module.build_proxy_url("https://loteria.org.gt/site/award")
        assert "super=true" in url

    def test_target_url_is_encoded(self, scraping_module):
        """The target carries its own query string; unencoded it would be parsed as
        parameters of the scrape.do call instead."""
        url = scraping_module.build_proxy_url(
            "https://loteria.org.gt/site/award-detail?id=291&sorteo=3133"
        )
        assert "url=https%3A%2F%2Floteria.org.gt%2Fsite%2Faward-detail%3Fid%3D291" in url
        # The target's own '&sorteo=' must not survive as a top-level separator.
        assert "&sorteo=3133" not in url

    def test_token_is_included(self, scraping_module):
        assert "token=test-token-123" in scraping_module.build_proxy_url("https://example.com")

    def test_the_token_travels_encrypted(self, scraping_module):
        """PR-051: the token is a query parameter, so http:// sends it in cleartext.

        The canary re-declares the URL (it cannot import this module without AWS), so its
        copy is read from the source text.
        """
        assert scraping_module.build_proxy_url("https://example.com").startswith("https://")

        canary = (
            Path(__file__).parents[1] / "integration" / "test_scraper_contract.py"
        ).read_text()
        assert 'BASE_PROXY_URL = "https://api.scrape.do/"' in canary

    def test_timeout_stays_above_the_proxy_give_up(self, scraping_module):
        """scrape.do itself takes ~57 s to return ROTATION_FAILED.

        The pre-PR-031.1 value of 25 s meant production never saw that error — only a local
        ReadTimeout — which is why the outage was misdiagnosed for two weeks. Must also
        leave room for a second call inside the Lambda's 120 s ceiling.
        """
        assert 58 <= scraping_module.PROXY_TIMEOUT <= 110


# ==========================================================================================
# Telemetry on the failure paths
# ==========================================================================================
class TestFetchViaProxyTelemetry:
    def test_timeout_emits_a_metric_and_re_raises(self, scraping_module):
        """The regression that kept ScrapeDo_Failed green through a two-week outage.

        ``record_scraper_status`` needs a response object, so the timeout path emitted
        nothing at all and the alarm had no datapoint to fire on.
        """
        with (
            patch.object(
                scraping_module.requests, "get", side_effect=requests.exceptions.ReadTimeout()
            ),
            patch.object(scraping_module, "record_scraper_no_response") as no_response,
        ):
            with pytest.raises(requests.exceptions.ReadTimeout):
                scraping_module.fetch_via_proxy("https://loteria.org.gt/site/award")

        no_response.assert_called_once()
        # The exception class name is what tells a reader whether it was a connect or a
        # read failure.
        assert no_response.call_args[0][0] == "ReadTimeout"

    def test_non_200_still_emits_the_status_metric(self, scraping_module):
        """PR-026 behaviour, re-asserted here so PR-031.1's try/except cannot regress it."""
        response = requests.Response()
        response.status_code = 429
        response._content = b"rate limited"

        with (
            patch.object(scraping_module.requests, "get", return_value=response),
            patch.object(scraping_module, "record_scraper_status") as status,
        ):
            with pytest.raises(scraping_module.ProxyRetryableError):
                scraping_module.fetch_via_proxy("https://loteria.org.gt/site/award")

        status.assert_called_once_with(429)

    def test_success_returns_the_response(self, scraping_module):
        response = requests.Response()
        response.status_code = 200
        response._content = b"<html></html>"

        with (
            patch.object(scraping_module.requests, "get", return_value=response),
            patch.object(scraping_module, "record_scraper_status"),
        ):
            assert scraping_module.fetch_via_proxy("https://loteria.org.gt") is response


# ==========================================================================================
# PR-051 — the token never leaves in an exception
# ==========================================================================================
def _raised_by(scraping_module, exc: Exception) -> BaseException:
    """What fetch_via_proxy raises when requests.get raises ``exc``."""
    with (
        patch.object(scraping_module.requests, "get", side_effect=exc),
        patch.object(scraping_module, "record_scraper_no_response"),
        pytest.raises(BaseException) as excinfo,
    ):
        scraping_module.fetch_via_proxy("https://loteria.org.gt/site/award")
    return excinfo.value


class TestTheTokenNeverLeavesInAnError:
    TOKEN = FAKE_TOKEN

    def test_a_real_connection_error_is_scrubbed(self, scraping_module):
        """Through the real requests stack, so the test breaks if its message format moves.

        Port 9 (discard) on loopback refuses at once; nothing leaves the machine.
        """
        with (
            patch.object(scraping_module, "BASE_PROXY_URL", "http://127.0.0.1:9/"),
            patch.object(scraping_module, "record_scraper_no_response"),
            pytest.raises(requests.exceptions.ConnectionError) as excinfo,
        ):
            scraping_module.fetch_via_proxy("https://loteria.org.gt/site/award")

        assert "token=***" in str(excinfo.value)
        assert self.TOKEN not in str(excinfo.value)

    @pytest.mark.parametrize(
        "exc_type",
        [
            requests.exceptions.ConnectionError,
            requests.exceptions.ConnectTimeout,
            requests.exceptions.ReadTimeout,
        ],
    )
    def test_the_class_survives_so_the_retry_still_engages(self, scraping_module, exc_type):
        """Step Functions matches the exact errorType; a wrapper would silently stop it."""
        raised = _raised_by(scraping_module, exc_type(f"with url: /?token={self.TOKEN}"))

        assert type(raised) is exc_type
        assert f'"{exc_type.__name__}"' in _extractor_retry_block()

    def test_nothing_unscrubbed_is_chained(self, scraping_module):
        """What the Lambda runtime prints is the whole chain, not just the last message."""
        import traceback

        raised = _raised_by(
            scraping_module, requests.exceptions.ConnectionError(f"/?token={self.TOKEN}&x=1")
        )
        printed = "".join(traceback.format_exception(raised))

        assert raised.__cause__ is None
        assert raised.__suppress_context__
        assert self.TOKEN not in printed

    def test_the_url_encoded_form_is_scrubbed_too(self, scraping_module):
        with patch.object(scraping_module, "SCRAPE_DO_TOKEN", "tok/en+1"):
            raised = _raised_by(
                scraping_module, requests.exceptions.ConnectionError("/?token=tok%2Fen%2B1")
            )

        assert str(raised) == "/?token=***"

    def test_a_class_that_cannot_take_a_message_still_scrubs(self, scraping_module):
        """requests' JSONDecodeError needs (msg, doc, pos); get() never raises it, but a
        TypeError inside the except would chain the original — token included."""
        original = requests.exceptions.JSONDecodeError(f"token={self.TOKEN}", "", 0)

        raised = _raised_by(scraping_module, original)

        assert type(raised) is requests.exceptions.RequestException
        assert self.TOKEN not in str(raised)
        assert raised.__context__ is None or raised.__suppress_context__


# ==========================================================================================
# PR-047 — which proxy failures the state machine retries
# ==========================================================================================
REPO = Path(__file__).parents[2]
ORCHESTRATION_TF = REPO / "terraform" / "modules" / "orchestration" / "main.tf"


def _proxy_answer(scraping_module, status_code: int):
    """Call fetch_via_proxy against a canned scrape.do answer; return what it raised."""
    response = requests.Response()
    response.status_code = status_code
    response._content = b"502 ROTATION_FAILED cannot connect target url"

    with (
        patch.object(scraping_module.requests, "get", return_value=response),
        patch.object(scraping_module, "record_scraper_status"),
        pytest.raises(scraping_module.ProxyHTTPError) as excinfo,
    ):
        scraping_module.fetch_via_proxy("https://loteria.org.gt/site/award")
    return excinfo.value


def _extractor_retry_block() -> str:
    """The text of RunExtractorLambda's Retry list, up to its Next."""
    tf = ORCHESTRATION_TF.read_text()
    state = tf[tf.index("RunExtractorLambda = {") :]
    return state[state.index("Retry = [") : state.index('Next = "RunTransformerGlueJob"')]


class TestProxyErrorClassification:
    @pytest.mark.parametrize("status_code", [502, 500, 503, 504, 429])
    def test_transient_answers_raise_the_retryable_error(self, scraping_module, status_code):
        err = _proxy_answer(scraping_module, status_code)

        # Step Functions matches the class NAME, never a base class, so the exact type is
        # the contract — isinstance would pass for the wrong class.
        assert type(err) is scraping_module.ProxyRetryableError
        assert err.status_code == status_code

    @pytest.mark.parametrize("status_code", [400, 401, 402, 403, 404])
    def test_permanent_answers_are_not_retryable(self, scraping_module, status_code):
        """A bad token or a spent quota is the same on the fourth attempt — retrying only
        delays the alert by ~41 minutes."""
        err = _proxy_answer(scraping_module, status_code)

        assert type(err) is scraping_module.ProxyHTTPError
        assert err.status_code == status_code

    def test_a_proxy_error_is_not_a_value_error(self, scraping_module):
        """So nothing written to catch a parsing failure can swallow an outage."""
        assert not issubclass(scraping_module.ProxyHTTPError, ValueError)

    def test_a_parse_failure_is_not_retryable(self, scraping_module):
        """The other half of the acceptance: a missing selector must keep failing once."""
        with pytest.raises(ValueError) as excinfo:
            scraping_module.extract_prize_body(BeautifulSoup("<html></html>", "html.parser"))

        assert not isinstance(excinfo.value, scraping_module.ProxyHTTPError)

    def test_the_message_keeps_the_status_and_url(self, scraping_module):
        """The alert email and the CloudWatch line read this; it was the old ValueError text."""
        err = _proxy_answer(scraping_module, 502)

        assert str(err) == "❌ Proxy error 502 para https://loteria.org.gt/site/award"


class TestTheStateMachineRetriesIt:
    def test_retryable_error_is_in_the_asl(self, scraping_module):
        """Rename the class and nothing fails — the retry just never engages again."""
        retry = _extractor_retry_block()

        assert f'["{scraping_module.ProxyRetryableError.__name__}"]' in retry

    @pytest.mark.parametrize("name", ["ProxyHTTPError", "ValueError", "States.ALL"])
    def test_deterministic_failures_are_not_retried(self, name):
        assert f'"{name}"' not in _extractor_retry_block()

    def test_the_failed_execution_alarm_no_longer_claims_there_is_no_retry(self):
        """It is the first sentence of the alert email (PR-031.2's follow-up)."""
        alarms = (REPO / "terraform" / "modules" / "observability" / "alarms.tf").read_text()
        readme = (REPO / "terraform" / "modules" / "observability" / "README.md").read_text()

        for text in (alarms, readme):
            assert "no Retry/Catch" not in text


# ==========================================================================================
# The prize-list locator
# ==========================================================================================
class TestExtractPrizeBody:
    def test_reads_the_prize_container(self, scraping_module, sorteo_soup):
        body = scraping_module.extract_prize_body(sorteo_soup)
        assert "01605 P .... 1,000,000.00" in body

    def test_collapses_the_rendered_whitespace_padding(self, scraping_module, sorteo_soup):
        """Keeps new raw files shaped like the 110 already in S3.

        The rendered page emits `00068        TT        .... 800.00`; the archive uses
        single spaces. parser.py tolerates both, but a mixed archive is a trap for anyone
        reprocessing it later.
        """
        body = scraping_module.extract_prize_body(sorteo_soup)

        assert "00068 TT .... 800.00" in body
        assert "  " not in body, "double spaces survived the collapse"

    def test_keeps_vendedor_lines(self, scraping_module, sorteo_soup):
        """`VENDIDO POR` lines attach a winner to the prize above them (parser.py:108).

        Dropping them would silently empty the vendor columns that gold_vendor_leaderboard
        and gold_geo_winnings are built from.
        """
        body = scraping_module.extract_prize_body(sorteo_soup)
        assert "VENDIDO POR PERSONA DE PRUEBA UNO" in body

    def test_keeps_section_labels(self, scraping_module, sorteo_soup):
        """Labels like MIL match no parser branch and are skipped — but they are part of the
        archived raw format, so their loss would be a silent format change."""
        body = scraping_module.extract_prize_body(sorteo_soup)
        assert "MIL" in body.split("\n")

    def test_rejects_a_page_without_the_container(self, scraping_module):
        """The site moving the prizes again must fail loudly, not write an empty BODY."""
        soup = BeautifulSoup(
            "<html><body><div class='card-body'></div></body></html>", "html.parser"
        )

        with pytest.raises(ValueError, match="lista-premios-columnas"):
            scraping_module.extract_prize_body(soup)

    def test_rejects_a_container_without_prize_lines(self, scraping_module):
        """THE regression test for the 2026-08 redesign.

        The failure mode was not a crash: the container existed and yielded text, it just
        was not the prize list. Anything that only checks "did we find an element" passes
        here — the guard has to look at the content.
        """
        soup = BeautifulSoup(
            "<div class='lista-premios-columnas'>ESTIMADO PUBLICO. Para cambiar sus "
            "billetes premiados deberá presentar su DPI.</div>",
            "html.parser",
        )

        with pytest.raises(ValueError, match="líneas de premio"):
            scraping_module.extract_prize_body(soup)

    def test_the_old_positional_selector_would_have_passed_silently(
        self, scraping_module, sorteo_soup
    ):
        """Documents why this PR exists, against the real post-redesign shape.

        The pre-PR-031.1 code took `div.card-body div.row` and read index [2] after checking
        `len(rows) >= 3`. On the current page that check still passes and index [2] still
        returns text — boilerplate, with no prize lines in it. The extractor would have
        uploaded that as the sorteo's BODY and the Step Function would have gone green.
        """
        rows = sorteo_soup.select("div.card-body div.row")
        assert len(rows) >= 3, "fixture must keep the trap intact"

        old_body = rows[2].get_text("\n")
        assert "ESTIMADO PUBLICO" in old_body

        import re

        assert re.findall(r"\d+\s+\w+\s+\.+\s+[\d,]+\.?\d*", old_body) == []
