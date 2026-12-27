# Daily trigger: EventBridge Scheduler starts the state machine with the season jobs.

resource "aws_iam_role" "scheduler" {
  name = "${local.name}-ingest-scheduler"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "start-ingest"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "states:StartExecution", Resource = aws_sfn_state_machine.ingest.arn }]
  })
}

resource "aws_scheduler_schedule" "daily_ingest" {
  name                         = "${local.name}-daily-ingest"
  description                  = "Daily API-Football ingest, after the quota reset"
  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = "UTC"
  state                        = var.schedule_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window { mode = "OFF" }

  target {
    arn      = aws_sfn_state_machine.ingest.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ jobs = var.ingest_jobs })

    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 3600
    }
  }
}
