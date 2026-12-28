# football-publish: after the Databricks job succeeds, reads the leaderboard tables through
# the SQL Statement API and writes data/*.json into the site bucket
# (footdata.publish.publish_handler), and copies player photos from API-Football's media
# server to img/players/. Its role can write only under data/ and img/players/ in that bucket.

resource "aws_iam_role" "publish" {
  name = "${local.name}-publish-lambda"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_cloudwatch_log_group" "publish" {
  name              = "/aws/lambda/${local.name}-publish"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role_policy" "publish" {
  name = "publish"
  role = aws_iam_role.publish.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.publish.arn}:*"
      },
      {
        Sid      = "DatabricksToken"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.databricks_token.arn
      },
      {
        Sid      = "WriteSiteData"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = ["${aws_s3_bucket.site.arn}/data/*", "${aws_s3_bucket.site.arn}/img/players/*"]
      },
      {
        Sid       = "ListStoredPhotos"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.site.arn
        Condition = { StringLike = { "s3:prefix" = ["img/players/*"] } }
      },
    ]
  })
}

resource "aws_lambda_function" "publish" {
  function_name    = "${local.name}-publish"
  role             = aws_iam_role.publish.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "footdata.publish.publish_handler"
  timeout          = 300 # a cold Starter Warehouse takes a minute or two to start
  memory_size      = 256
  filename         = local.lambda_zip
  source_code_hash = filebase64sha256(local.lambda_zip)

  environment {
    variables = {
      DATABRICKS_HOST           = var.databricks_host
      DATABRICKS_TOKEN_PARAM    = aws_ssm_parameter.databricks_token.name
      DATABRICKS_WAREHOUSE_NAME = var.databricks_warehouse_name
      SITE_BUCKET               = aws_s3_bucket.site.bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.publish, aws_iam_role_policy.publish]
}
