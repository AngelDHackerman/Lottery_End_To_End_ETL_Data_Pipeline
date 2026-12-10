# Input variables for the "lake-formation" module.

variable "partitioned_bucket_arn" {
  description = "ARN of the partitioned data bucket; its silver/ prefix gets registered with Lake Formation."
  type        = string
}

variable "glue_crawler_role_arn" {
  description = "ARN of the Glue crawler role receiving the LF grants."
  type        = string
}

variable "database_name" {
  description = "Name of the Glue catalog database the grants apply to (from module.catalog)."
  type        = string
}

variable "enable_iam_allowed_principals_compat" {
  description = "Keep the IAMAllowedPrincipals database grant for LF Hybrid access mode compatibility. Disable only after moving the account to full LF enforcement."
  type        = bool
  default     = true
}

# --- Gold layer role (PR-022; the only one since PR-055.3) ---
# Hybrid mode does NOT exempt it from LF: tables created under an LF-governed database
# (like the gold_* tables from the manual PR-021 runs) require explicit LF grants for a
# principal to DROP/CREATE them, regardless of IAM. Without them the gold Lambda fails
# DeleteTable ("Insufficient Lake Formation permission(s): Required Drop") and its CTAS
# fails CreateTable.
variable "gold_purge_lambda_role_arn" {
  description = "ARN of the gold Lambda role (lottery-gold-purge): runs the gold CTAS and swaps the tables (PR-055.2), so it needs CREATE_TABLE on the database and ALTER, DROP and SELECT on its tables."
  type        = string
}
