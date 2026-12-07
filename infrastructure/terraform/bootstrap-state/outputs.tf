output "bucket_name" {
  description = "Destination-owned S3 bucket for the separate application Terraform state."
  value       = aws_s3_bucket.state.id
}

output "bucket_region" {
  description = "AWS Region used for the destination state bucket."
  value       = var.aws_region
}
