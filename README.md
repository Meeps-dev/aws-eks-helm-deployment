# AWS EKS, Helm and Kustomize — Users and Posts API

A hands-on cloud and platform engineering project that deploys a containerized FastAPI application on Amazon EKS, backed by private PostgreSQL on Amazon RDS. The project covers infrastructure as code, workload identity, immutable container delivery, Kubernetes packaging, application ingress, rolling deployments, failure recovery and cost-aware teardown.

**Project goal:** build and operate a secure, repeatable Kubernetes application platform, then prove its behaviour through actual deployment and recovery tests.

**Environment:** AWS Stockholm (`eu-north-1`), Kubernetes 1.36, two Availability Zones. This is a restricted development lab, not a production-approved service.

## Technology stack

| Layer | Technology |
| --- | --- |
| Application | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| Database | Amazon RDS PostgreSQL 15 |
| Containers | Docker, Amazon ECR, immutable SHA-256 image digests |
| Infrastructure | Terraform, Amazon VPC, EKS managed node groups |
| Kubernetes packaging | Helm and Kustomize |
| External access | AWS Load Balancer Controller, Application Load Balancer |
| Identity and secrets | IAM, IRSA, EKS Pod Identity, AWS Secrets Manager, Secrets Store CSI |
| Validation | GitHub Actions, pytest, Ruff, Helm lint, Kustomize, Gitleaks |
| Observability | Kubernetes events, ALB target health, Amazon CloudWatch |

## What the platform does

An operator on an approved public IPv4 address accesses the API through an internet-facing ALB. The load balancer forwards HTTP directly to two FastAPI Pod IPs in private EKS subnets. A ClusterIP Service selects the Pods; its EndpointSlices provide backend discovery for the controller. Both replicas access the same isolated, encrypted RDS database using certificate-verified PostgreSQL TLS.

Terraform provisions the AWS resources. Helm manages the live API release and its separate database migration release. Kustomize provides alternative environment manifests for validation, not a second owner of the running application. GitHub Actions validates changes; image publication and live deployment use guarded local commands.

## Implementation summary

| Stage | Work delivered or investigated |
| --- | --- |
| Day 99 | Local Compose preflight, application tests, migrations, readiness failure and persistence |
| Day 100 | Two-AZ VPC, private EKS managed nodes, encrypted storage and remote state |
| Day 101 | Load Balancer Controller, IRSA, Pod Identity and CSI secret delivery |
| Day 102 | Immutable AMD64 ECR images, Helm charts, Kustomize overlays and validation-only CI |
| Day 103 | Private RDS, separate database credentials, TLS, migrations and API deployment |
| Day 104 | Restricted ingress, ALB IP targets, graceful rolling replacement and Helm recovery |
| Day 105 | Service selector, health-check and image-pull failure exercises; documentation and cleanup preparation |

Day 105 drill results and infrastructure deletion require their own verified evidence. They are not marked passed merely because the procedures have been prepared.

## Key engineering results

| Experiment | Successful requests | Observed success |
| --- | ---: | ---: |
| Initial image upgrade | 85 / 87 | 97.701% |
| Protected rolling restart | 116 / 116 | 100% |
| Controlled upgrade and rollback, all phases | 317 / 319 | 99.373% |
| Rollback and post-rollback phases | 187 / 187 | 100% |

The first image upgrade completed but produced two HTTP 502 responses. CloudWatch recorded two ALB-generated 502s and two target connection errors. The leading diagnosis was asynchronous deregistration of terminating Pod IPs.

The remediation combined ALB readiness gates with a 40-second preStop delay, a 30-second Uvicorn graceful shutdown timeout and a 90-second Pod termination grace period. The protected rolling restart recorded zero failed requests across 116 samples.

The later controlled release exercise deployed v1.0.2 in Helm revision 6 and restored the protected v1.0.1 revision 5 as new revision 7. Both client timeouts occurred before rollback; the actual rollback and recovery phases had no failed probes. The full experiment did not pass its stricter zero-failure criterion. Database records were preserved, and the restored release had two healthy ALB targets.

These are measured lab outcomes, not an availability SLA or proof of uninterrupted operation under every workload.

## Repository structure

```text
aws-eks-helm-deployment/
|
+-- application/users-posts-app/   FastAPI, Docker, Compose, Alembic
+-- infrastructure/terraform/    AWS modules, environments, state bootstrap
+-- helm/users-posts-chart/        Live application and schema chart
+-- helm/platform/                Controller configuration
+-- kubernetes/platform/          Namespace, identity, CSI and CA resources
+-- kustomize/                     Base, dev, prod and migration overlays
+-- scripts/                       Guarded access and release commands
+-- .github/workflows/             Validation-only CI
+-- docs/                          Diaries, evidence and operations
+-- README.md                      Project overview
```

Private destination Terraform configuration, kubeconfig, local recovery files and credentials are excluded from Git under `.migration/`. The destination state is kept independently of the original source-account state.

## Deployment reference

| Setting | Value |
| --- | --- |
| AWS profile | `meeps-753833838884` |
| Region | `eu-north-1` |
| EKS cluster | `meeps-eks-helm-dev-eks` |
| Kubernetes context | `users-posts-app-stockholm` |
| Namespace | `meeps-dev` |
| ECR repository | `users-posts-app` |
| Helm release | `users-posts-dev` |
| Deployment | `users-posts-api` |
| Service | `users-posts-svc` (ClusterIP, 80 -> 8000) |
| Ingress | `users-posts-ingress` |
| Migration release | `users-posts-schema` |
| Database | `meeps-eks-helm-dev-postgres` |

The following inspection commands describe the provisioned environment. Do not recreate it after teardown solely to run them. Confirm authorization and the selected AWS account before any live operation.

```bash
aws login --profile meeps-753833838884 --region eu-north-1
source scripts/load-eks-context.sh
kubectl config current-context
kubectl get deployment,svc,ingress -n meeps-dev
kubectl get targetgroupbinding -n meeps-dev
helm history users-posts-dev -n meeps-dev
```

The existing release entrypoints are:

```bash
# Set these explicitly from reviewed source, registry output and Helm history.
# UNIQUE_TAG: an unused tag; IMAGE_DIGEST: a verified full SHA-256 digest.
# HELM_REVISION: a compatible, previously successful revision number.
bash application/users-posts-app/scripts/package.sh --tag "$UNIQUE_TAG"
bash application/users-posts-app/scripts/deploy.sh --image-digest "$IMAGE_DIGEST"
bash application/users-posts-app/scripts/rollback.sh --revision "$HELM_REVISION"
```

The normal deployment wrapper runs the schema migration separately before upgrading the API. Rollback does not downgrade PostgreSQL or reverse Alembic migrations. No live deployment is authorized by this documentation.

## Security and cost decisions

- Private worker nodes, isolated encrypted RDS, restricted database ingress and TLS `verify-full`.
- Scoped workload identity, read-only CSI credential delivery and separate application/admin secrets; no plaintext database credentials in manifests.
- Non-root containers, dropped capabilities, read-only root filesystem, disabled privilege escalation, RuntimeDefault seccomp and restricted Pod Security Admission.
- Operator-only HTTP ingress. Client HTTPS, ACM and Route 53 were deferred because no domain was available. Application authentication, WAF and development NetworkPolicy were not enabled.
- The recorded final image scan still contained four HIGH and two MEDIUM findings. The temporary restricted-lab exception expired on 5 December 2026 at 23:59 UTC or upon lab completion, whichever came first. The later approval record also retained an unfilled CVE placeholder. No renewed approval is established here.
- One NAT gateway and a Single-AZ RDS instance reduce development costs but introduce availability limitations.

The 4 December cost review recorded estimated usage of $12.60, offset by credits, with $107.40 of account-plan credits remaining. No destination budget alerts were configured. This historical snapshot is not today's balance or a forecast; resources continue to incur charges while provisioned.

## Project status and reproducibility

The original London account became inaccessible. Stockholm was an independent rebuild with a fresh database and separate Terraform state, not a migration of old-account resources or data.

The last recorded live verification showed Helm revision 7 running v1.0.1 with image digest `sha256:8d9da86358a701b26efaacd2394e8b351001cc97cdcc2bc84cdcba78acc70529`. At the 6 December repository review, the tracked application source still declared v1.0.2, the chart appVersion was 1.0.0 and the tracked Helm/Kustomize defaults referenced an older digest. Private overrides matched the restored live release. Reconciliation remains an explicit outstanding decision, not an automatic redeployment.

The latest inspected hosted CI run (47423231797, commit `babe20e5f8dc86b5c23c3b39c1f3da351eee6f45`) passed. It does not cover this subsequent documentation revision. Historical credential comparison and repository secret scans passed; final staged-source and history scanning must be repeated before publishing the final changes.

Preserve required data and evidence before removing Kubernetes-created AWS resources. Keep the load balancer controller running until application ALBs, listeners, target groups and support resources are deleted. Review the destination-only Terraform destroy plan and independently verify residual resources and billing. RDS development settings skip the final snapshot, so destruction must never be treated as a backup procedure.

**Completion status:** application deployment, protected restart and release restoration were demonstrated. Final failure-drill evidence, current security acceptance, source/runtime consistency, teardown and billing closure require verification. No completed teardown is claimed.

## Proposed production improvements

- Add authenticated HTTPS endpoints, WAF and a reviewed NetworkPolicy design.
- Remediate residual CVEs; enforce exact-image scan approval, provenance and promotion gates.
- Improve workload-specific network isolation, multi-AZ database availability and NAT resilience.
- Add tested backups, recovery objectives, continuous monitoring and deployment SLOs.
- Automate environment-specific promotion and drift reconciliation through a future GitOps workflow.
