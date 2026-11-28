# EKS and Helm Development Terraform Root

This root module will manage the AWS development infrastructure for the EKS and Helm deployment project.

## Remote backend workflow

1. Identify the existing Terraform state bucket.
2. Confirm encryption, versioning, public-access blocking, and state-lock permissions.
3. Copy `backend.hcl.example` to the ignored `backend.hcl`.
4. Replace the placeholder bucket name.
5. Initialise with:

```bash
terraform init -backend-config=backend.hcl