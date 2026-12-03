# EKS and Helm architecture

The source targets account `753833838884` in Stockholm (`eu-north-1`). Application
source is `application/users-posts-app/`, and immutable images are published to
ECR repository `users-posts-app`. The chart at `helm/users-posts-chart/` supplies
the `users-posts-dev` Helm release with the separate resource names defined in
[the naming standard](../standards/eks-helm-naming-and-tags.md).

```mermaid
flowchart TB
    Developer[Developer workstation]
    GitHub[GitHub validation]
    Terraform[Terraform]
    Developer --> GitHub
    Developer --> Terraform
    Developer --> ECR

    subgraph AWS["AWS 753833838884 · eu-north-1"]
        State["Private versioned S3 state"]
        ECR["ECR users-posts-app"]
        Secrets["Secrets Manager"]
        Logs["CloudWatch logs"]
        EKSAPI["EKS control plane · restricted public /32 and private endpoint"]
        subgraph VPC["Two Availability Zones"]
            NAT["One development NAT gateway"]
            ALB["Optional controller-created ALB"]
            Nodes["Two private managed nodes"]
            Controller["AWS Load Balancer Controller"]
            API["Deployment users-posts-api"]
            Service["Service users-posts-svc"]
            Identity["ServiceAccount users-posts-sa"]
            CSI["CSI · users-posts-db-secrets"]
            Schema["users-posts-schema · users-posts-migrate Job"]
            RDS["Private PostgreSQL · verified TLS"]
        end
    end

    Terraform --> State
    Terraform --> EKSAPI
    Terraform --> VPC
    ECR --> Nodes
    Nodes --> NAT
    Identity --> API
    Secrets --> CSI
    CSI --> API
    ALB --> Service
    Service --> API
    Controller --> ALB
    Schema --> RDS
    API --> RDS
    EKSAPI --> Logs
```

Helm owns the application and transient schema releases. Terraform owns AWS
infrastructure, IAM, Pod Identity and managed add-ons. Platform manifests supply
shared prerequisites. Kustomize is an alternative rendering/reference package;
apply one application owner in a namespace. CI validates code and manifests; it
does not publish images or deploy the cluster.

Ingress is an optional phase and remained disabled at the verified 2 December
2026 naming cutover, along with HPA and NetworkPolicy. See
[the live verification record](../evidence/migration-2026-12-02/naming-cutover-validation.json).
The one-NAT and Single-AZ database choices are development cost decisions.
