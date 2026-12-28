output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "state_machine_arn" {
  value = aws_sfn_state_machine.ingest.arn
}

output "api_key_parameter" {
  value = aws_ssm_parameter.api_key.name
}

output "run_now" {
  description = "Start a run by hand (same input as the daily schedule)."
  value       = "aws stepfunctions start-execution --profile football --state-machine-arn ${aws_sfn_state_machine.ingest.arn} --input '${jsonencode({ jobs = var.ingest_jobs })}'"
}

output "site_url" {
  description = "The leaderboard (CloudFront default domain)."
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "site_bucket" {
  value = aws_s3_bucket.site.bucket
}

output "site_distribution_id" {
  value = aws_cloudfront_distribution.site.id
}
