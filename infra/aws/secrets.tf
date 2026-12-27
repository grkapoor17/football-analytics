# The API-Football key, encrypted with the AWS-managed aws/ssm key (free).
#
# Terraform only creates the parameter with a placeholder and then ignores its
# value, so the real key never enters Terraform state or git. Set it once with:
#   aws ssm put-parameter --profile football --name /football-analytics/api-football-key \
#     --type SecureString --overwrite --value '<key>'

resource "aws_ssm_parameter" "api_key" {
  name        = "/football-analytics/api-football-key"
  description = "API-Football key (value set outside Terraform)"
  type        = "SecureString"
  value       = "set-me"

  lifecycle {
    ignore_changes = [value]
  }
}
