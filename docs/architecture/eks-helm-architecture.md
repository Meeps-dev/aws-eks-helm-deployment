# AWS EKS, Helm and Kustomize — Architecture and Engineering Flows

- A standalone technical explanation of the Users and Posts API platform. All diagrams use plain text and can be read directly in GitHub, a terminal or a Markdown editor without a diagram renderer.

- The diagrams describe the historical Stockholm development lab used during deployment and release testing in December 2026. Its [teardown and final AWS checks](../evidence/day105/final-aws-verification.txt) completed on 7 December; the verified encrypted snapshot and secured state backend remain retained. Production security approval is not established.

## 1. High-level platform architecture

```text
                         Approved operator IPv4 /32
                                      | HTTP :80
                                      v
+--------------------------------------------------------------------------+
|  AWS VPC 10.60.0.0/16 -- Stockholm (eu-north-1)                          |
|                                                                          |
|  PUBLIC SUBNETS -- TWO AVAILABILITY ZONES                                |
|                                                                          |
|           +---------------------------------------------------+          |
|           | Internet-facing Application Load Balancer         |          |
|           | IPv4 / HTTP 80                                    |          |
|           +---------------------------------------------------+          |
|                                     |                                    |
|                                     v                                    |
|           +---------------------------------------------------+          |
|           | AWS target group: IP targets / port 8000          |          |
|           | Health check: GET /ready -> HTTP 200              |          |
|           +---------------------------------------------------+          |
|                                     |                                    |
|                    +----------------+----------------+                   |
|                    |                                 |                   |
|  PRIVATE EKS SUBNETS                                                     |
|                    v                                 v                   |
|       +-------------------------+       +-------------------------+      |
|       | FastAPI Pod A           |       | FastAPI Pod B           |      |
|       | Private worker          |       | Private worker          |      |
|       +-------------------------+       +-------------------------+      |
|                    |                                 |                   |
|                    +----------------+----------------+                   |
|                                     | PostgreSQL TLS :5432               |
|  ISOLATED DATABASE SUBNETS                                               |
|                                     v                                    |
|                       +---------------------------+                      |
|                       | Private RDS PostgreSQL 15 |                      |
|                       | Encrypted storage         |                      |
|                       +---------------------------+                      |
+--------------------------------------------------------------------------+
```

- The application ALB occupies two public subnets. Its target group registers the FastAPI Pod IPs on port 8000, rather than forwarding through a NodePort or the Service ClusterIP. The application workers and database are not publicly accessible. The database verifies TLS certificates and hostnames using `sslmode=verify-full`.

- Client HTTPS was deferred because no operator-controlled domain was available. The external HTTP listener was restricted to the operator's current public IPv4 `/32`; only synthetic lab data was intended for use. The API has no application authentication.

## 2. Network and infrastructure flow

```text
Terraform -- verified Stockholm destination configuration
    |
    +--> S3 remote state (encrypted, versioned, native lockfile)
    |
    +--> VPC 10.60.0.0/16
    |       |
    |       +--> Public subnets --> Internet Gateway
    |       |         |
    |       |         +--> One NAT Gateway + Elastic IP
    |       |         +--> Public ALB subnets (controller uses tags)
    |       |
    |       +--> Private EKS subnets --> NAT --> Internet
    |       |         |
    |       |         +--> Two private managed t3.small workers
    |       |
    |       +--> Isolated RDS subnets
    |                 +--> No Internet Gateway or NAT default route
    |
    +--> EKS control plane + access entries + managed add-ons
    +--> ECR repository + lifecycle policy
    +--> RDS PostgreSQL + DB security group
    +--> IAM roles + controller IRSA + application Pod Identity
    +--> Secrets Manager metadata + CloudWatch control-plane logs
```

| Boundary | AZ `eu-north-1a` | AZ `eu-north-1b` |
| --- | --- | --- |
| Public subnet CIDRs | `10.60.0.0/24` | `10.60.1.0/24` |
| Private EKS subnet CIDRs | `10.60.16.0/20` | `10.60.32.0/20` |
| Isolated RDS subnet CIDRs | `10.60.48.0/24` | `10.60.49.0/24` |

- The recorded design uses Kubernetes 1.36, a private and restricted public EKS API endpoint, two private AMD64 `t3.small` On-Demand workers with encrypted 30 GiB gp3 roots and IMDSv2, and a private Single-AZ `db.t4g.micro` PostgreSQL 15.20 instance with 20 GiB encrypted gp3 storage. The RDS subnet group spans two Availability Zones, but the database instance itself is Single-AZ. RDS inbound TCP 5432 is limited to the configured shared EKS security-group boundary, not a dedicated per-Pod security group.

## 3. CI validation and immutable image delivery

```text
Developer changes source / Terraform / Kubernetes manifests
                        |
                        v
                Git commit / push / PR
                        |
                        v
                GitHub Actions validation
                        |
        +---------------+----------------+
        |                                |
        v                                v
  Application checks              Infrastructure checks
  - Ruff / pytest                 - Terraform validation
  - Dependency audit              - Helm lint and render
  - Container checks              - Kustomize render
  - Repository secret scan        - Manifest consistency
        |                                |
        +---------------+----------------+
                        |
                 All checks pass?
                   /          \
                  No          Yes
                  |            |
             Fix changes       v
                       Approved local packaging
                               |
                               v
                       Docker build linux/amd64
                               |
                               v
                       Publish immutable ECR tag
                               |
                               v
                       Verify SHA-256 digest
                               |
                               v
                     Scan AMD64 image + review CVEs
                         /                 \
                       Reject             Approve
                         |                   |
                   Remediate / stop          v
                                    Deploy approved digest
```

- GitHub Actions performs validation only; it does not publish images or provision/deploy the EKS environment. The guarded local `package.sh` entrypoint builds and pushes the image. ECR uses immutable tags, encryption and scan-on-push; an OCI index may point to a separate Linux AMD64 manifest that must be selected for the basic scan. Approval is tied to the actual deployed digest, not merely a version or tag.

The latest inspected hosted validation passed on commit `babe20e5f8dc86b5c23c3b39c1f3da351eee6f45` (run 47423231797). This is historical evidence and does not cover later documentation or source changes.

## 4. Helm deployment and migration flow

```text
Verified image digest + private destination values
                        |
                        v
             Render / validate Helm chart
                        |
                        v
             Transient users-posts-schema release
                        |
                        v
               users-posts-migrate Job
                        |
                        +--> Alembic --> Private RDS
                        |
               Migration succeeds?
                  /           \
                 No           Yes
                 |             |
           Stop upgrade        v
           Existing API   users-posts-dev release
           remains live        |
                               v
                         users-posts-api Deployment
                               |
                               v
                           Two ready Pods
                               |
                               v
                        Remove transient schema release
```

- The normal guarded deployment command runs database migrations separately from application replicas. For the Day 104 version-only upgrades, a reviewed direct Helm image upgrade avoided unnecessary schema migrations. The chart supports development and production-reference values. Kustomize renders the same application model through its `dev`, `prod` and `dev-migration` overlays; it must not be applied over resources already owned by Helm.

## 5. Ingress reconciliation and actual request routing

```text
KUBERNETES CONTROL / DISCOVERY PATH

                         Helm release
                              |
               +--------------+--------------+
               |                             |
               v                             v
  Ingress users-posts-ingress      Service users-posts-svc
  class: alb                       ClusterIP 80 -> 8000
               |                             |
               |                    Pod label selector
               |                             |
               |                       EndpointSlices
               |                             |
               +--------------+--------------+
                              v
                 AWS Load Balancer Controller
                    (dedicated IRSA role)
                              |
         +--------------------+--------------------+
         |                    |                    |
         v                    v                    v
      AWS ALB             Listeners            Target group
                                                   |
                                      TargetGroupBinding links
                                      Service to target group
                                                   |
                                                   v
                                         Pod IP registration

APPLICATION DATA PATH

Authorized client --> ALB :80 --> Target group (ip) --> Pod IP :8000
                                                           |
                                                           v
                                                  RDS :5432 (TLS)
```

- The controller reconciles the Kubernetes desired configuration with AWS resources. `kubernetes.io/role/elb=1` tags enable public subnet discovery. The AWS target group is an ALB resource; TargetGroupBinding is the Kubernetes association that enables target registration. The Service and EndpointSlices inform target discovery; they are not extra network hops in IP target mode.

## 6. Workload identity and database secret delivery

```text
FastAPI Pod / users-posts-sa
    |
    +--> EKS Pod Identity association
    |         |
    |         v
    |    Application IAM role (least privilege)
    |         |
    |         +--> GetSecretValue / DescribeSecret
    |                Exact application secret ARN only
    |         X--> RDS administrator secret (denied)
    |
    +--> Secrets Store CSI / AWS provider
              |
              v
         AWS Secrets Manager
         meeps/eks-helm/dev/database
              |
              v
         Read-only CSI file mount
         /mnt/secrets-store/database.json
              |
              v
         Application reads credentials
              |
              +--> RDS CA bundle from meeps-rds-ca ConfigMap
              |
              v
         PostgreSQL as meeps_app, TLS verify-full
```

- The CSI provider retrieves the application secret using the workload identity; the API consumes the mounted JSON file. The app uses `meeps_app`, not the separate RDS master identity. The regional CA file is `/mnt/rds-ca/eu-north-1-bundle.pem`. Native Kubernetes Secret synchronization is not used for database credentials Secrets Manager values remain outside Terraform state. The controller's IRSA role is separate from application Pod Identity.

- Containers run as UID/GID 10001 with a read-only root filesystem, all Linux capabilities dropped, privilege escalation disabled and RuntimeDefault seccomp. The namespace uses restricted Pod Security Admission. Historical exact-credential and Gitleaks checks passed; new changes still require final scanning.

## 7. Application health and resilient rolling replacement

```text
Startup / liveness probe --> /health --> API process running

Kubernetes readiness --+
                       +--> /ready --> Database SELECT 1
ALB health check ------+                     |
                                             +--> DB reachable: 200
                                             +--> DB unavailable: 503

NEW POD ADMISSION AND REPLACEMENT

Two old healthy Pods (maxUnavailable: 0)
                    |
                    v
Add one surge Pod (maxSurge: 1)
                    |
                    v
Application readiness and ALB target registration
                    |
                    v
Application /ready passes + ALB target healthy
                    |
                    v
Injected ALB readiness gate becomes True
                    |
                    v
New Pod becomes available (minReadySeconds: 5)
                    |
                    v
Old Pod enters termination
                    |
                    +--> Endpoint/ALB deregistration begins
                    |    asynchronously (30s deregistration delay)
                    |
                    +--> preStop: keep process available for 40s
                              |
                              v
                         SIGTERM / Uvicorn graceful shutdown
                         Up to 30s for in-flight work
                              |
                              v
                         Container exits (90s total grace budget)
                    |
                    v
Repeat until both new replicas are healthy
```

- The namespace readiness-gate label enables injection into newly admitted Pods when a matching Service and IP TargetGroupBinding exist. It does not retroactively change running Pods. The preStop delay is a lab tuning decision to reduce the deregistration race; it does not guarantee every request survives a rollout. The PDB permits one unavailable replica during eligible voluntary disruptions and is not a universal rollout guarantee.

## 8. Failure diagnosis and recovery flows

```text
SERVICE SELECTOR FAILURE

Wrong selector --> No matching endpoints --> Controller reconciliation
      |                                              |
      v                                              v
Compare Pod labels with Service selector       Target removal / draining
      |                                              |
      +----------------------+-----------------------+
                             v
                      Restore exact selector
                             |
                             v
                  EndpointSlices + healthy targets

INGRESS HEALTH-CHECK FAILURE

Invalid path --> HTTP 404 --> Target.ResponseCodeMismatch
      |
      v
Inspect Ingress, controller logs and AWS target health
      |
      v
Restore /ready --> Wait for 200 and healthy targets

IMAGE-PULL FAILURE

Nonexistent digest --> ErrImagePull / ImagePullBackOff
      |
      v
Inspect Pod events, ECR digest and failed Helm revision
      |
      v
Rollback to verified protected revision --> Healthy release
```

- These are the intended Day 105 fault-injection and recovery paths. An ALB with no registered targets can return 503; an ALB with all registered targets unhealthy can fail open, so an invalid health-check path need not produce a failed external request. The image-pull drill depends on a valid security assessment and a healthy baseline. Record actual evidence; no successful Day 105 drill is asserted here without its report.

## 9. Recorded upgrade and rollback flow

```text
Initial image upgrade
    +--> 85/87 successful probes; two ALB 502s
    +--> CloudWatch: two target connection errors
    +--> Suspected asynchronous deregistration race
                     |
                     v
Install 40s preStop + 90s termination grace
                     |
                     v
Protected rolling restart
    +--> 116/116 successful probes
                     |
                     v
Helm revision 5: v1.0.1 (protected baseline)
                     |
                     v
Helm revision 6: v1.0.2 (candidate)
    +--> One timeout during upgrade
    +--> One timeout during candidate steady phase
                     |
                     v
helm rollback users-posts-dev 5
                     |
                     v
Helm revision 7: v1.0.1 (restored protected baseline)
    +--> Rollback + recovery: 187/187 successful probes
    +--> Two healthy targets; original DB records preserved
```

- The complete controlled experiment recorded 317/319 successful requests (99.373%), failing its strict zero-failure criterion even though Helm recovery itself succeeded. The two timeouts occurred before rollback and their cause was not proven. The first rollout, protected restart and controlled rollback are separate experiments. Helm rollback restores historical Kubernetes release configuration as a new revision; it does not revert Git or database schema.

At the last recorded live validation the restored image digest was `sha256:8d9da86358a701b26efaacd2394e8b351001cc97cdcc2bc84cdcba78acc70529`. The tracked source and default chart/overlay image references were not yet reconciled with that live state. Both reviewed later image scans recorded four HIGH and two MEDIUM findings; the temporary exception has expired and no fresh approval is established.

## 10. Resource ownership and cleanup flow

```text
Terraform                  -> AWS infrastructure and managed add-ons
Helm application release   -> Deployment, Service, Ingress, ConfigMap, PDB
Helm schema release        -> Transient migration Job and ConfigMap
Platform manifests         -> Namespace, ServiceAccount, CSI and CA
Load Balancer Controller   -> AWS ALB, listeners, TGs and support resources
Kustomize                  -> Alternative reference rendering (not live owner)
GitHub Actions             -> Validation, not live deployment

ORDERED TEARDOWN

Preserve required data, state and evidence
                  |
                  v
Remove app/schema Helm releases and Ingress
                  |
                  v
Controller reconciles ALB / listeners / TG / support SG deletion
                  |
                  v
Verify those AWS resources are gone
                  |
                  v
Remove remaining Helm/platform workloads and controller
                  |
                  v
Review destination-only Terraform destroy plan
                  |
                  +--> Review ECR retention and RDS data-loss decision
                  |
                  v
Apply approved plan while preserving required bootstrap state
                  |
                  v
Verify cluster, nodes, NAT, RDS, logs, IAM, ENIs and residual costs
```

- Terraform manages the Pod Identity association and CSI add-on, so remove those through their owner rather than blindly deleting resources out of band. The destination ECR repository is Terraform-managed and has `force_delete=false`; populated images may block destruction. A retention or deletion decision must be reviewed before applying the destroy plan. The state bucket has separate bootstrap ownership and must not be force-emptied during workload cleanup. The RDS development configuration skips a final snapshot and deletes automated backups; preserve required data before deletion.

## 11. Resource identity reference

| Resource | Approved name or path |
| --- | --- |
| AWS destination | Account `753833838884`, Region `eu-north-1` |
| Terraform working root | `.migration/753833838884-eu-north-1/infrastructure/terraform/environments/dev` |
| Kubernetes context | `users-posts-app-stockholm` |
| EKS cluster / node group | `meeps-eks-helm-dev-eks` / `meeps-eks-helm-dev-ng` |
| Namespace | `meeps-dev` |
| Application chart / release | `users-posts-chart` / `users-posts-dev` |
| API Deployment / Service | `users-posts-api` / `users-posts-svc` |
| Ingress / PDB | `users-posts-ingress` / `users-posts-pdb` |
| Application SA / SPC | `users-posts-sa` / `users-posts-db-secrets` |
| Schema release / Job | `users-posts-schema` / `users-posts-migrate` |
| Controller release | `aws-load-balancer-controller` |
| ECR repository | `users-posts-app` |
| RDS instance | `meeps-eks-helm-dev-postgres` |
| State bucket / key | `meeps-terraform-state-753833838884-eu-north-1` / `aws-eks-helm-deployment/dev/terraform.tfstate` |

## 12. Development trade-offs and production improvements

- The Stockholm account is a separate rebuild with independent state and a fresh database. Historical London resources and data were not recovered. A single NAT gateway, Single-AZ RDS, two small workers and short log/backup retention limit cost but reduce resilience. HTTPS, ACM and Route 53 are deferred, the API is unauthenticated, development HPA and NetworkPolicy are disabled, and residual image CVEs remain. The 4 December cost snapshot was estimated $12.60 gross usage, offset by credits, with approximately $107.40 remaining and no configured destination budgets. It does not represent present costs.

Production improvements would include authenticated HTTPS, WAF, patched images, enforced network policies, workload-specific isolation, multi-AZ database and egress design, backup/restore testing, deployment SLOs, richer telemetry and automated GitOps promotion. None of these proposals is presented as already deployed.
