## A reusable environment-loading script

#!/usr/bin/env bash

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export AWS_REGION="eu-west-2"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""

export PROJECT="meeps-eks-helm"
export NAME_PREFIX="meeps-eks-helm-dev"

export CLUSTER_NAME="${NAME_PREFIX}-eks"
export LBC_ROLE_NAME="${NAME_PREFIX}-lbc-role"
export LBC_POLICY_NAME="${NAME_PREFIX}-lbc-policy"

export TF_ROOT="$REPO_ROOT/infrastructure/terraform/environments/dev"
export KUBECONFIG="$REPO_ROOT/kubeconfig-eks-helm"

export LBC_HELM_DIR="$REPO_ROOT/helm/platform/aws-load-balancer-controller"

cd "$REPO_ROOT"

source "$LBC_HELM_DIR/versions.env"

export LBC_CHART_VERSION
export LBC_APP_VERSION

export VPC_ID="$(
  terraform -chdir="$TF_ROOT" output -json network |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["vpc_id"])'
)"

export LBC_ROLE_ARN="$(
  aws iam get-role \
    --role-name "$LBC_ROLE_NAME" \
    --query 'Role.Arn' \
    --output text
)"

AWS_ENDPOINT="$(
  aws eks describe-cluster \
    --name "$CLUSTER_NAME" \
    --query 'cluster.endpoint' \
    --output text
)"

KUBE_ENDPOINT="$(
  kubectl config view --minify \
    -o jsonpath='{.clusters[0].cluster.server}'
)"

if [[ -z "$AWS_ENDPOINT" || "$AWS_ENDPOINT" != "$KUBE_ENDPOINT" ]]; then
  echo "STOP: Kubernetes endpoint mismatch"
  return 1
fi

if [[ "$(kubectl config current-context)" != "meeps-eks-helm-dev" ]]; then
  echo "STOP: Incorrect Kubernetes context"
  return 1
fi

if [[ "$VPC_ID" != vpc-* ]]; then
  echo "STOP: Invalid VPC identifier"
  return 1
fi

if [[ "$LBC_ROLE_ARN" != arn:aws:iam::*:role/meeps-eks-helm-dev-lbc-role ]]; then
  echo "STOP: Invalid controller role ARN"
  return 1
fi

echo "EKS_CONTEXT_LOADED"
