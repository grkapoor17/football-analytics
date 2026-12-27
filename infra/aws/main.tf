# football-analytics on AWS: daily API-Football ingest into S3.
#
#   EventBridge Scheduler (daily) -> Step Functions "football-ingest"
#     for each season job, in order (current season first, then backfill):
#       Lambda plan  -> what to fetch within today's quota
#       Lambda fetch -> one chunk of requests at a time, raw JSON into S3
#   Failed / timed-out runs -> SNS email
#
# Account: the `football` project (aws login --profile football), region us-east-2.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  # Bucket name comes from backend.hcl (see backend.hcl.example):
  #   terraform init -backend-config=backend.hcl
  backend "s3" {
    key          = "football-analytics/aws.tfstate"
    region       = "us-east-2"
    profile      = "football"
    encrypt      = true
    use_lockfile = true # S3-native lock, no DynamoDB table needed
  }
}

provider "aws" {
  profile = "football"
  region  = var.region
  default_tags {
    tags = { Project = "football-analytics", ManagedBy = "terraform", Stack = "aws" }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name       = "football"
  account_id = data.aws_caller_identity.current.account_id
}
