# football-databricks-job: starts the Databricks job football_daily after the sync and
# reports its state (footdata.databricks_job.job_handler). The state machine loops
# Wait -> status until the run is done. Its role can only write logs and read the
# Databricks token: no S3 access.

resource "aws_iam_role" "databricks_job" {
  name = "${local.name}-databricks-job-lambda"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_cloudwatch_log_group" "databricks_job" {
  name              = "/aws/lambda/${local.name}-databricks-job"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role_policy" "databricks_job" {
  name = "databricks-job"
  role = aws_iam_role.databricks_job.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.databricks_job.arn}:*"
      },
      {
        Sid      = "DatabricksToken"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.databricks_token.arn
      },
    ]
  })
}

resource "aws_lambda_function" "databricks_job" {
  function_name    = "${local.name}-databricks-job"
  role             = aws_iam_role.databricks_job.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "footdata.databricks_job.job_handler"
  timeout          = 60
  memory_size      = 128
  filename         = local.lambda_zip
  source_code_hash = filebase64sha256(local.lambda_zip)

  environment {
    variables = {
      DATABRICKS_HOST        = var.databricks_host
      DATABRICKS_TOKEN_PARAM = aws_ssm_parameter.databricks_token.name
      DATABRICKS_JOB_NAME    = var.databricks_job_name
    }
  }

  depends_on = [aws_cloudwatch_log_group.databricks_job, aws_iam_role_policy.databricks_job]
}
