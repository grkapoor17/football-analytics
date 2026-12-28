# football-sync: pushes new raw objects from S3 into the Databricks bronze volume
# (footdata.sync.sync_handler). Its own role: it can read raw/, keep its cursor in
# state/, and read the Databricks token. Plan/fetch can't see that token.

resource "aws_iam_role" "sync" {
  name = "${local.name}-sync-lambda"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_cloudwatch_log_group" "sync" {
  name              = "/aws/lambda/${local.name}-sync"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role_policy" "sync" {
  name = "sync"
  role = aws_iam_role.sync.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.sync.arn}:*"
      },
      {
        Sid      = "ReadRaw"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.raw.arn}/raw/*"
      },
      {
        Sid      = "Cursor"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.raw.arn}/state/*"
      },
      {
        Sid       = "List"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.raw.arn
        Condition = { StringLike = { "s3:prefix" = ["raw/*", "state/*"] } }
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

resource "aws_lambda_function" "sync" {
  function_name    = "${local.name}-sync"
  role             = aws_iam_role.sync.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "footdata.sync.sync_handler"
  timeout          = 900
  memory_size      = 1536 # gzip + 32 reader threads during the first big sync
  filename         = local.lambda_zip
  source_code_hash = filebase64sha256(local.lambda_zip)

  environment {
    variables = {
      RAW_BUCKET             = aws_s3_bucket.raw.bucket
      RAW_PREFIX             = "raw/"
      DATABRICKS_HOST        = var.databricks_host
      DATABRICKS_TOKEN_PARAM = aws_ssm_parameter.databricks_token.name
      DATABRICKS_VOLUME_PATH = var.databricks_volume_path
      SYNC_MAX_OBJECTS       = "30000"
    }
  }

  depends_on = [aws_cloudwatch_log_group.sync, aws_iam_role_policy.sync]
}
