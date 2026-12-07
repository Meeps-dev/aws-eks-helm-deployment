terraform {
  required_version = "~> 1.15.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.73.0"
    }
  }
}

# Intentionally use Terraform's default local backend. This bootstrap state
# must stay separate from the application state stored in the new S3 bucket.
