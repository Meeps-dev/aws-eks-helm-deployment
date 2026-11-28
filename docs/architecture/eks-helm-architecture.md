cat > docs/architecture/eks-helm-architecture.md <<'EOF'
# EKS and Helm Deployment Architecture

## Architecture diagram

```mermaid
flowchart TB
    Developer[Developer Workstation]
    GitHub[GitHub Repository]
    Terraform[Terraform]
    ECR[Amazon ECR]
    Secrets[AWS Secrets Manager]
    Logs[Amazon CloudWatch Logs]

    Developer --> GitHub
    Developer --> Terraform
    GitHub --> ECR
    Terraform --> AWS

    subgraph AWS["AWS Account — eu-west-2"]
        EKSAPI["Amazon EKS Control Plane
        Private endpoint enabled
        Public endpoint restricted"]

        subgraph VPC["VPC — Two Availability Zones"]
            subgraph Public["Public Subnets"]
                ALB["Application Load Balancer"]
                NAT["Temporary NAT Gateway
                Development cost exception"]
            end

            subgraph PrivateNodes["Private EKS Node Subnets"]
                NodeA["Managed Node A"]
                NodeB["Managed Node B"]

                Pods["FastAPI Pods
                Helm-managed"]
                LBC["AWS Load Balancer Controller"]
                CSI["Secrets Store CSI Provider"]
            end

            subgraph PrivateDB["Private Database Subnets"]
                RDS["Amazon RDS PostgreSQL
                Public access disabled"]
            end
        end
    end

    Terraform --> EKSAPI
    Terraform --> VPC
    ECR --> NodeA
    ECR --> NodeB

    ALB --> Pods
    NodeA --> Pods
    NodeB --> Pods

    LBC --> ALB
    Pods --> RDS
    Secrets --> CSI
    CSI --> Pods
    EKSAPI --> Logs