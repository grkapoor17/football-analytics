# The orchestrator. Standard workflow: ~50 state transitions per daily run (40 for ingest + sync, ~10 polling the Databricks job, 2 publishing),
# well inside the 4,000/month free tier.

resource "aws_iam_role" "sfn" {
  name = "${local.name}-ingest-sfn"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "states.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "sfn" {
  name = "invoke-ingest-lambdas"
  role = aws_iam_role.sfn.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = flatten([for f in concat(values(aws_lambda_function.ingest), [aws_lambda_function.sync, aws_lambda_function.databricks_job, aws_lambda_function.publish]) : [f.arn, "${f.arn}:*"]])
    }]
  })
}

resource "aws_sfn_state_machine" "ingest" {
  name     = "${local.name}-ingest"
  role_arn = aws_iam_role.sfn.arn
  type     = "STANDARD"
  definition = templatefile("${path.module}/ingest.asl.json", {
    plan_function_arn    = aws_lambda_function.ingest["plan"].arn
    fetch_function_arn   = aws_lambda_function.ingest["fetch"].arn
    sync_function_arn    = aws_lambda_function.sync.arn
    job_function_arn     = aws_lambda_function.databricks_job.arn
    publish_function_arn = aws_lambda_function.publish.arn
  })
}
