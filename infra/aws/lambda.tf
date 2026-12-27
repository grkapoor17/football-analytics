# Two functions from one zip (built by scripts/build_lambda.py):
#   football-plan   footdata.handlers.plan_handler
#   football-fetch  footdata.handlers.fetch_handler

locals {
  lambda_zip = "${path.module}/../../dist/footdata-lambda.zip"
  lambda_env = {
    RAW_BUCKET                  = aws_s3_bucket.raw.bucket
    RAW_PREFIX                  = "raw/"
    API_FOOTBALL_KEY_PARAM      = aws_ssm_parameter.api_key.name
    API_FOOTBALL_BATCH_SIZE     = tostring(var.api_batch_size)
    API_FOOTBALL_MIN_INTERVAL_S = tostring(var.api_min_interval_s)
    API_FOOTBALL_RESERVE        = "2"
    REQUESTS_PER_CHUNK          = tostring(var.requests_per_chunk)
  }
  functions = {
    plan  = { handler = "footdata.handlers.plan_handler", timeout = 120, memory = 512 }
    fetch = { handler = "footdata.handlers.fetch_handler", timeout = 900, memory = 256 }
  }
}

resource "aws_iam_role" "lambda" {
  name = "${local.name}-ingest-lambda"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

# Least privilege: its own log groups, the raw/ prefix of one bucket, one parameter.
resource "aws_iam_role_policy" "lambda" {
  name = "ingest"
  role = aws_iam_role.lambda.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = [for lg in aws_cloudwatch_log_group.lambda : "${lg.arn}:*"]
      },
      {
        Sid      = "RawObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.raw.arn}/raw/*"
      },
      {
        Sid       = "ListRaw"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.raw.arn
        Condition = { StringLike = { "s3:prefix" = ["raw/*"] } }
      },
      {
        Sid      = "ApiKey"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.api_key.arn
      },
    ]
  })
}

# Created up front so logs expire instead of piling up forever.
resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "ingest" {
  for_each         = local.functions
  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = each.value.handler
  timeout          = each.value.timeout
  memory_size      = each.value.memory
  filename         = local.lambda_zip
  source_code_hash = filebase64sha256(local.lambda_zip)

  environment {
    variables = local.lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}
