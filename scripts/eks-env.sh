# Source this file to select the destination in scripts/eks-target.json.
# Bash and zsh are supported; loading the environment makes no AWS calls.

if [ -n "${ZSH_VERSION:-}" ]; then
  _meeps_env_file="${(%):-%x}"
elif [ -n "${BASH_VERSION:-}" ]; then
  _meeps_env_file="${BASH_SOURCE[0]}"
else
  printf '%s\n' 'Source scripts/eks-env.sh from Bash or zsh.' >&2
  return 1
fi

_eks_restore_environment() {
  local project_root exports kube_context kube_arn expected_arn check_dir
  project_root="$(cd "$(dirname "$_meeps_env_file")/.." && pwd)" || return 1
  exports="$(command python3 "$project_root/scripts/eks_target.py" --shell --require-files)" || return 1

  # Retired credentials and Terraform overrides must not override this profile.
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_SECURITY_TOKEN
  unset TF_DATA_DIR TF_WORKSPACE TF_CLI_ARGS TF_CLI_ARGS_init TF_CLI_ARGS_plan TF_CLI_ARGS_apply
  unset TF_VAR_cluster_admin_trusted_principal_arn TF_VAR_cluster_endpoint_public_access_cidrs
  eval "$exports"
  export AWS_CLI_AUTO_PROMPT=off
  export MEEPS_EKS_AUTO_REFRESH="${MEEPS_EKS_AUTO_REFRESH:-1}"
  export NODE_GROUP_NAME="${NAME_PREFIX}-ng"
  export NODE_ROLE_NAME="${NAME_PREFIX}-node-role"
  export ADMIN_ROLE_NAME="${NAME_PREFIX}-admin-role"
  export CNI_ROLE_NAME="${NAME_PREFIX}-vpc-cni-role"
  export LBC_ROLE_NAME="${NAME_PREFIX}-lbc-role"
  export LBC_POLICY_NAME="${NAME_PREFIX}-lbc-policy"
  export LBC_HELM_DIR="$project_root/helm/platform/aws-load-balancer-controller"

  kube_context="$(MEEPS_EKS_AUTO_REFRESH=0 kubectl --kubeconfig "$KUBECONFIG" config current-context)" || return 1
  kube_arn="$(MEEPS_EKS_AUTO_REFRESH=0 kubectl --kubeconfig "$KUBECONFIG" config view --minify -o 'jsonpath={.clusters[0].name}')" || return 1
  expected_arn="arn:aws:eks:${AWS_REGION}:${MEEPS_EKS_EXPECTED_ACCOUNT}:cluster/${CLUSTER_NAME}"
  if [ "$kube_context" != "$KUBE_CONTEXT" ] || [ "$kube_arn" != "$expected_arn" ]; then
    printf '%s\n' 'The configured kubeconfig does not select the expected destination cluster.' >&2
    return 1
  fi
  check_dir="$(mktemp -d /tmp/eks-helm-validation.XXXXXX)" || return 1
  export CHECK_DIR="$check_dir"
  . "$project_root/scripts/eks-shell.sh" || return 1
  printf 'Environment restored.\nAccount: %s\nRegion: %s\nContext: %s\nCHECK_DIR: %s\n' \
    "$MEEPS_EKS_EXPECTED_ACCOUNT" "$AWS_REGION" "$kube_context" "$CHECK_DIR"
}

if _eks_restore_environment; then
  unset -f _eks_restore_environment
  unset _meeps_env_file
  set -o pipefail
else
  unset -f _eks_restore_environment
  unset _meeps_env_file
  return 1
fi
