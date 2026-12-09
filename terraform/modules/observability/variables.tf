# Input variables for the "observability" module.

variable "environment" {
  description = "Deployment environment suffix used in resource names (e.g. \"prod\")."
  type        = string
}

variable "alert_email" {
  description = "Email address subscribed to the alerts topic. Empty = no subscription. The recipient must confirm the subscription email AWS sends (PR-028 documents this in tfvars)."
  type        = string
  default     = ""
}

# --- Dashboard (PR-024) ---
# The dashboard reads metrics only, so these are names/ARNs for identifying series —
# nothing here creates a dependency on the observed resources' internals.

variable "aws_region" {
  description = "Region the dashboard's widgets query."
  type        = string
}

variable "state_machine_arn" {
  description = "ARN of the pipeline state machine (AWS/States StateMachineArn dimension)."
  type        = string
}

variable "extractor_lambda_name" {
  description = "Name of the extractor Lambda (AWS/Lambda FunctionName dimension)."
  type        = string
}

variable "gold_purge_lambda_name" {
  description = "Name of the gold-purge Lambda (AWS/Lambda FunctionName dimension)."
  type        = string
}

variable "athena_workgroup_name" {
  description = "Athena workgroup the gold CTAS runs in (AWS/Athena WorkGroup dimension)."
  type        = string
}

variable "glue_output_log_group_name" {
  description = "Log group holding the Glue job's stdout (structured JSON). Source for the transform log widget — Glue publishes no per-job CloudWatch metrics for Python Shell jobs, so logs are the only Glue-side signal. From module.etl_glue (PR-023)."
  type        = string
}

variable "glue_error_log_group_name" {
  description = "Log group holding the Glue job's stderr/tracebacks. Source for the error log widget. From module.etl_glue (PR-023)."
  type        = string
}

variable "metrics_namespace" {
  description = "CloudWatch namespace holding the pipeline's custom metrics. MUST match loteria.common.metrics.NAMESPACE and the iam module's metrics_namespace, or the scraper widget plots nothing and the ScrapeDo_Failed alarm never leaves INSUFFICIENT_DATA."
  type        = string
  default     = "Loteria/Pipeline"
}

# --- Alarms (PR-025) ---

variable "premios_crawler_name" {
  description = "Name of the silver premios crawler. Used to scope the crawler-failure EventBridge rule (Glue publishes no crawler metrics, so a failed crawl is only visible as an event)."
  type        = string
}

variable "sorteos_crawler_name" {
  description = "Name of the silver sorteos crawler. Same purpose as premios_crawler_name."
  type        = string
}

variable "weekly_rule_name" {
  description = "Name of the weekly EventBridge trigger rule. Referenced in the dead-man's-switch alarm description so the notification names the thing to go check."
  type        = string
}

variable "no_success_alarm_days" {
  description = "Days without a successful execution before the dead-man's-switch alarm fires. The roadmap asked for 8; CloudWatch caps an alarm's total evaluation period (period x evaluation_periods) at 604,800 s = 7 days, and this alarm uses a 1-day period, so 7 is the hard maximum. 7 also suits the weekly cadence: a healthy week always contains one success, and a missed run alarms at the next UTC midnight."
  type        = number
  default     = 7

  validation {
    condition     = var.no_success_alarm_days >= 1 && var.no_success_alarm_days <= 7
    error_message = "no_success_alarm_days must be between 1 and 7 — CloudWatch rejects an alarm whose period x evaluation_periods exceeds 604,800 seconds (7 days)."
  }
}

# --- S3 object-count emitter (PR-027) ---
# Deferred here from PR-024, which listed "S3 object counts under raw/, silver/, gold/" as a
# dashboard widget and allowed punting the emitter to this PR.

variable "enable_object_count_emitter" {
  description = "Create the hourly per-layer S3 object-count Lambda + its schedule. False removes the Lambda, its log group, the rule and the metrics; the dashboard widget stays (it renders empty) so turning this back on needs no dashboard change."
  type        = bool
  default     = true
}

variable "partitioned_bucket_name" {
  description = "Bucket holding the medallion prefixes the emitter counts (from module.storage)."
  type        = string
}

variable "object_count_lambda_role_arn" {
  description = "Execution role ARN for the object-count Lambda (from module.iam). List + PutMetricData only — no GetObject."
  type        = string
}

variable "object_count_prefixes" {
  description = "S3 prefixes to count, one metric series each. The trailing slash matters (it is the S3 prefix); the Layer dimension is the name with slashes stripped. `processed/` is excluded on purpose — the frozen legacy prefix orphaned by PR-012 and retired by PR-058."
  type        = list(string)
  default     = ["raw/", "silver/", "gold/"]
}

variable "object_count_schedule_expression" {
  description = "EventBridge schedule for the emitter. Hourly per the roadmap — far more often than the weekly pipeline changes anything, but cheap, and the fine grain makes a manual backfill or an accidental delete visible as a step rather than a daily average."
  type        = string
  default     = "rate(1 hour)"
}

variable "log_retention_days" {
  description = "Retention for the object-count Lambda's log group. Matches the PR-023 default."
  type        = number
  default     = 30
}

# --- PR-042.2: the Gold retention alarm ---
variable "gold_purge_log_group_name" {
  description = "Log group of the gold-purge Lambda. The retention alarm is built on a metric filter over this group rather than on an AWS/States metric, because RetireGold's Catch swallows the failure by design — the execution succeeds and no service metric ever records it."
  type        = string
}
