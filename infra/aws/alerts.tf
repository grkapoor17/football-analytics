# Email when a run fails, times out or is aborted. Step Functions publishes status
# changes to the default EventBridge bus; this rule forwards the bad ones to SNS.
# After the first apply, AWS emails a confirmation link that must be clicked.

resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "EventBridgePublish"
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.alerts.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.ingest_failed.arn } }
    }]
  })
}

resource "aws_cloudwatch_event_rule" "ingest_failed" {
  name        = "${local.name}-ingest-failed"
  description = "football-ingest execution failed, timed out or was aborted"
  event_pattern = jsonencode({
    source        = ["aws.states"]
    "detail-type" = ["Step Functions Execution Status Change"]
    detail = {
      status          = ["FAILED", "TIMED_OUT", "ABORTED"]
      stateMachineArn = [aws_sfn_state_machine.ingest.arn]
    }
  })
}

resource "aws_cloudwatch_event_target" "ingest_failed_email" {
  rule = aws_cloudwatch_event_rule.ingest_failed.name
  arn  = aws_sns_topic.alerts.arn

  input_transformer {
    input_paths = {
      status    = "$.detail.status"
      execution = "$.detail.name"
      started   = "$.detail.startDate"
    }
    input_template = "\"football-ingest run <execution> ended with status <status>. Open Step Functions in the AWS console (us-east-2) to see which step failed.\""
  }
}
