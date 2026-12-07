# Input variables for the "orchestration" module.

variable "environment" {
  description = "Deployment environment suffix used in resource names (e.g. \"prod\")."
  type        = string
}

# --- IAM (from module.iam) ---
variable "sfn_execution_role_arn" {
  description = "ARN of the Step Functions execution role."
  type        = string
}

variable "eventbridge_to_sfn_role_arn" {
  description = "ARN of the EventBridge -> Step Functions role."
  type        = string
}

# --- Pipeline pieces the Step Function drives (from etl-lambda / etl-glue / catalog) ---
variable "extractor_lambda_arn" {
  description = "ARN of the extractor Lambda function."
  type        = string
}

variable "glue_job_name" {
  description = "Name of the transform Glue job."
  type        = string
}

variable "premios_crawler_name" {
  description = "Name of the silver premios crawler."
  type        = string
}

variable "sorteos_crawler_name" {
  description = "Name of the silver sorteos crawler."
  type        = string
}

# --- Gold layer (PR-022) ---
variable "partitioned_bucket_name" {
  description = "Name of the partitioned bucket. The gold Lambda builds each table under its gold/<folder>/run=<generation>/ and retires old generations there (GOLD_BUCKET)."
  type        = string
}

variable "database_name" {
  description = "Glue catalog database the CTAS statements target (from module.catalog.db_name)."
  type        = string
}

variable "athena_workgroup_name" {
  description = "Athena workgroup the gold CTAS runs in (from module.catalog.athena_workgroup_name)."
  type        = string
}

variable "gold_purge_lambda_role_arn" {
  description = "Execution role ARN for the gold-purge Lambda (from module.iam)."
  type        = string
}

# --- Observability (PR-023) ---
variable "log_retention_days" {
  description = "Retention for the gold-purge Lambda + Step Functions log groups. 0 = never expire."
  type        = number
  default     = 30
}

variable "sfn_log_level" {
  description = "Step Functions execution logging level: OFF, ERROR, FATAL or ALL. OFF skips both the log group and the logging_configuration."
  type        = string
  default     = "ALL"

  validation {
    condition     = contains(["OFF", "ERROR", "FATAL", "ALL"], var.sfn_log_level)
    error_message = "sfn_log_level must be one of OFF, ERROR, FATAL, ALL."
  }
}

variable "sfn_include_execution_data" {
  description = "Include state input/output payloads in the Step Functions logs."
  type        = bool
  default     = true
}

# --- Silver-crawler completion polling (PR-026.1) ---
# The state machine waits for both silver crawlers to finish before building gold. There is
# no `.sync` integration for startCrawler, so "waiting" means polling GetCrawler in a loop.

variable "crawler_poll_interval_seconds" {
  description = "Seconds to wait between GetCrawler polls while a silver crawler runs. 30 keeps the extra latency under a poll interval without spamming the Glue API (a crawl takes minutes, not seconds)."
  type        = number
  default     = 30

  validation {
    condition     = var.crawler_poll_interval_seconds >= 5 && var.crawler_poll_interval_seconds <= 300
    error_message = "crawler_poll_interval_seconds must be between 5 and 300."
  }
}

variable "crawler_poll_max_attempts" {
  description = "Polls before the execution fails with CrawlerPollTimeout. Guards against a hung crawler looping forever. Default 30 x 30 s = 15 minutes; the observed worst case is 4m26s wall clock, of which only the first ~46 s is catalog work — the rest is the crawler's own teardown before it reports READY."
  type        = number
  default     = 30

  validation {
    condition     = var.crawler_poll_max_attempts >= 1 && var.crawler_poll_max_attempts <= 200
    error_message = "crawler_poll_max_attempts must be between 1 and 200."
  }
}

# --- PR-033: the Silver data-quality gate ---
variable "enable_silver_dq" {
  description = "Insert the DQ gate into the state machine. False renders the definition exactly as it was before PR-033 (byte-identical), so the stack can be applied before the DQ job artifacts have been built and uploaded. Must match module.etl_glue's flag — with it true here and false there, the machine would start a Glue job that does not exist."
  type        = bool
  default     = true
}

variable "dq_glue_job_name" {
  description = "Name of the Silver data-quality Glue job (from module.etl_glue). Started with the .sync integration between the silver crawlers and the gold CTAS map. Null when the gate is disabled — the states that reference it are not rendered."
  type        = string
  default     = null
}

variable "dq_log_group_name" {
  description = "Per-job log group holding the DQ verdict. Quoted in the SNS alert body and the Fail state's cause so the reader is told exactly where to look, instead of being told that something failed. Null when the gate is disabled."
  type        = string
  default     = null
}

variable "alerts_topic_arn" {
  description = "ARN of the SNS alerts topic the DQ failure is published to. Passed in as a STRING built by the root module, not as module.observability's output: observability already consumes this module (dashboard + alarms name the state machine, the gold-purge Lambda and the weekly rule), so taking its output here would be a module cycle."
  type        = string
}

# --- PR-042.2: retention of old Gold generations ---
variable "gold_keep_previous_generations" {
  description = "How many generations to keep BEHIND the live one when RetireGold runs. 1 gives 'live plus one', which is what makes the runbook's rollback possible: re-point the catalog at the previous generation. The Lambda REFUSES 0 rather than honouring it — retention that can delete its own rollback target is not retention — so this is validated here too, where the error costs a plan instead of a run. Raise it to keep more history; each extra generation is a full copy of Gold (~1.6 MB today)."
  type        = number
  default     = 1

  validation {
    condition     = var.gold_keep_previous_generations >= 1
    error_message = "gold_keep_previous_generations must be at least 1: keeping zero previous generations leaves the swap with no rollback target."
  }
}
