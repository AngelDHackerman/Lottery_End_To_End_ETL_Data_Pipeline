import json
import os

import boto3

# Cloning into a new account should only require changing the secret name in ONE place:
# the LOTERIA_SECRET_NAME env var (set by Terraform — see terraform/modules/etl-lambda).
# The defaults keep the current prod behaviour when the vars are unset.
# PR-034: the B105 suppression below. This is the secret's NAME in Secrets Manager, not its
# value — bandit's hardcoded-password heuristic fires on any assignment to an identifier
# containing "secret". The name is deliberately public: it is what the IAM policies scope to,
# and it appears in terraform/ and in the runbooks.
DEFAULT_SECRET_NAME = "lottery_secret_prod_2"  # nosec B105
DEFAULT_REGION = "us-east-1"


def get_scrape_do_token() -> str:
    """Return the scrape.do token from Secrets Manager.

    PR-062: the token is the only value this module reads. The secret used to carry the data
    bucket's ARN too (and, until PR-041.2, the simple bucket's), and ``get_secrets()`` handed
    both back as one dict. A bucket name is not a secret: Terraform already passes it to
    every component as ``PARTITIONED_BUCKET``, and reading it from here is what made the
    transformer's Glue role need ``secretsmanager:GetSecretValue`` on a secret that also
    holds the token. Any other key still in the payload is ignored, so the owner can remove
    the old bucket keys by hand at any time after the deploy.

    A missing secret or a missing key raises (``ClientError`` or ``KeyError``) instead of
    returning something empty: this runs at the extractor's import, and a blank token would
    only surface later as a 401 from the proxy.
    """
    secret_name = os.environ.get("LOTERIA_SECRET_NAME", DEFAULT_SECRET_NAME)
    region_name = os.environ.get("AWS_REGION", DEFAULT_REGION)
    client = boto3.session.Session().client(service_name="secretsmanager", region_name=region_name)
    response = client.get_secret_value(SecretId=secret_name)
    return json.loads(response["SecretString"])["scrape_do_token"]
