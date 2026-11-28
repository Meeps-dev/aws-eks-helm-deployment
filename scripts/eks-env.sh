# Source this file from inside the repository: source scripts/eks-env.sh
# Bash and zsh are supported. Sourcing keeps exports in the current terminal.

_eks_restore_environment() {
  local project_root kube_path kube_context check_dir

  project_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    printf '%s\n' 'Run this from inside the aws-eks-helm-deployment repository.' >&2
    return 1
  }

  kube_path="$project_root/infrastructure/terraform/environments/dev/kubeconfig-eks-helm"
  if [ ! -s "$kube_path" ]; then
    printf 'Working kubeconfig not found: %s\n' "$kube_path" >&2
    return 1
  fi

  kube_context="$(kubectl --kubeconfig "$kube_path" config current-context)" || return 1
  if [ "$kube_context" != 'meeps-eks-helm-dev' ]; then
    printf 'Unexpected Kubernetes context: %s\n' "$kube_context" >&2
    return 1
  fi

  check_dir="$(mktemp -d /tmp/eks-helm-validation.XXXXXX)" || return 1

  export AWS_REGION="eu-west-2"
  export AWS_DEFAULT_REGION="$AWS_REGION"
  export AWS_PAGER=""
  export PROJECT="meeps-eks-helm"
  export NAME_PREFIX="meeps-eks-helm-dev"
  export CLUSTER_NAME="${NAME_PREFIX}-eks"
  export NODE_GROUP_NAME="${NAME_PREFIX}-ng"
  export NODE_ROLE_NAME="${NAME_PREFIX}-node-role"
  export ADMIN_ROLE_NAME="${NAME_PREFIX}-admin-role"
  export CNI_ROLE_NAME="${NAME_PREFIX}-vpc-cni-role"
  export LBC_ROLE_NAME="${NAME_PREFIX}-lbc-role"
  export LBC_POLICY_NAME="${NAME_PREFIX}-lbc-policy"
  export TF_ROOT="$project_root/infrastructure/terraform/environments/dev"
  export KUBECONFIG="$kube_path"
  export CHECK_DIR="$check_dir"

  # PATH shims also cover kubectl/helm launched by Python validation snippets.
  . "$project_root/scripts/eks-shell.sh" || return 1

  printf 'Environment restored.\nContext: %s\nKUBECONFIG: %s\nCHECK_DIR: %s\n' \
    "$kube_context" "$KUBECONFIG" "$CHECK_DIR"
}

if _eks_restore_environment; then
  unset -f _eks_restore_environment
  set -o pipefail
else
  unset -f _eks_restore_environment
  return 1
fi
