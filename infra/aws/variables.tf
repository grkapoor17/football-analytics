variable "region" {
  description = "The football project's home region (other regions are denied by the AWS project)."
  type        = string
  default     = "us-east-2"
}

variable "alert_email" {
  description = "Where failed-run alerts go. Set in terraform.tfvars (not committed)."
  type        = string
}

variable "ingest_jobs" {
  description = <<-EOT
    Seasons to ingest each run, in priority order. The current season goes first with
    refresh_index = true (fixtures get rescheduled); finished seasons use "if_missing".
    Free plan: only 2022-2024 seasons are allowed. On Pro, put the current season first.
  EOT
  # refresh_index is a string on purpose: a list mixing true and "if_missing" gets
  # unified to strings anyway, so make that explicit and validate it.
  type = list(object({
    season        = number
    refresh_index = string # "true" | "false" | "if_missing"
  }))
  validation {
    condition     = alltrue([for j in var.ingest_jobs : contains(["true", "false", "if_missing"], j.refresh_index)])
    error_message = "refresh_index must be \"true\", \"false\" or \"if_missing\"."
  }
  default = [
    { season = 2024, refresh_index = "if_missing" },
    { season = 2023, refresh_index = "if_missing" },
    { season = 2022, refresh_index = "if_missing" },
  ]
}

variable "api_batch_size" {
  description = "Matches per API request: 1 on the free plan, up to 20 with `ids=` on paid plans."
  type        = number
  default     = 1
}

variable "api_min_interval_s" {
  description = "Seconds between API requests. Free plan allows 10/minute."
  type        = number
  default     = 6.5
}

variable "requests_per_chunk" {
  description = "API requests per fetch Lambda invocation. Keep chunk time well under 15 min."
  type        = number
  default     = 60
}

variable "schedule_expression" {
  description = "When the daily run starts (UTC). The API quota resets a few minutes after 00:00 UTC."
  type        = string
  default     = "cron(30 0 * * ? *)"
}

variable "schedule_enabled" {
  description = "Turn the daily schedule off without destroying anything."
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "databricks_host" {
  description = "Databricks workspace URL, e.g. https://dbc-xxxx.cloud.databricks.com (set in terraform.tfvars)."
  type        = string
}

variable "databricks_volume_path" {
  description = "Unity Catalog volume the sync Lambda writes raw NDJSON parts into."
  type        = string
  default     = "/Volumes/football/bronze/raw"
}

variable "databricks_job_name" {
  description = "Databricks job started after each sync (deployed by the bundle in databricks/)."
  type        = string
  default     = "football_daily"
}

variable "databricks_warehouse_name" {
  description = "SQL warehouse the publish Lambda queries (Free Edition has one)."
  type        = string
  default     = "Serverless Starter Warehouse"
}
