import os

import boto3

# Cloning into a new account should only require changing the parameter's name in ONE place:
# the SCRAPE_DO_PARAMETER_NAME env var (set by Terraform — see terraform/modules/etl-lambda).
# The defaults keep the current prod behaviour when the vars are unset. The name is
# deliberately public: it is what the IAM policy scopes to.
DEFAULT_PARAMETER_NAME = "/loteria/prod/scrape_do_token"
DEFAULT_REGION = "us-east-1"


def get_scrape_do_token() -> str:
    """Return the scrape.do token from SSM Parameter Store.

    PR-070: the token moved here from Secrets Manager, whose rotation, replication and
    resource policies nothing used. The parameter is a SecureString whose value is the token
    itself, not a JSON document. It is encrypted with the AWS managed key ``aws/ssm``, which
    any principal of the account may use through SSM, so ``ssm:GetParameter`` on the parameter
    is the only grant the extractor's role needs.

    Always reads the latest version. Terraform never reads the value: a
    ``data "aws_ssm_parameter"`` would decrypt it into the state.

    A missing parameter raises ``ClientError`` instead of returning something empty: this runs
    at the extractor's import, and a blank token would only surface later as a 401 from the
    proxy.
    """
    name = os.environ.get("SCRAPE_DO_PARAMETER_NAME", DEFAULT_PARAMETER_NAME)
    region_name = os.environ.get("AWS_REGION", DEFAULT_REGION)
    client = boto3.session.Session().client(service_name="ssm", region_name=region_name)
    return client.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
