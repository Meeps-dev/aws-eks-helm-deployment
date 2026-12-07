variable "expected_aws_account_id" {
  description = "Destination account that must own the independent state bucket."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_aws_account_id))
    error_message = "The expected AWS account ID must contain exactly 12 digits."
  }
}

variable "aws_region" {
  description = "Destination AWS Region for the state bucket and provider."
  type        = string
  nullable    = false

  validation {
    condition = (
      can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]+$", var.aws_region))
      && length(var.aws_region) <= 28
    )
    error_message = "Use a valid AWS Region code, for example eu-north-1, no longer than 28 characters."
  }
}
