# Source from Bash or zsh to enable EKS access checks for shell and child processes.

if [ -n "${ZSH_VERSION:-}" ]; then
  _meeps_eks_hook_file="${(%):-%x}"
elif [ -n "${BASH_VERSION:-}" ]; then
  _meeps_eks_hook_file="${BASH_SOURCE[0]}"
else
  return 0
fi

_meeps_eks_scripts="$(cd "$(dirname "$_meeps_eks_hook_file")" 2>/dev/null && pwd)" || return 0
unset _meeps_eks_hook_file
if [ ! -r "$_meeps_eks_scripts/eks-access.py" ] ||
   [ ! -r "$_meeps_eks_scripts/eks-client.py" ] ||
   [ ! -x "$_meeps_eks_scripts/bin/kubectl" ] ||
   [ ! -x "$_meeps_eks_scripts/bin/helm" ]; then
  unset _meeps_eks_scripts
  return 0
fi

# Restore the tracked destination in project terminals without AWS calls.
# An explicit migration selection remains in use when its target keys are set.
case "${PWD:-}/" in
  "${_meeps_eks_scripts%/scripts}/"*) _meeps_eks_project_terminal=1 ;;
  *) _meeps_eks_project_terminal=0 ;;
esac
if [ -r "$_meeps_eks_scripts/eks-target.json" ] &&
   [ "$_meeps_eks_project_terminal" -eq 1 ] &&
   [ -z "${MEEPS_EKS_TF_ROOT+x}${MEEPS_EKS_EXPECTED_ACCOUNT+x}${MEEPS_EKS_REGION+x}${MEEPS_EKS_KUBECONFIG+x}" ]; then
  _meeps_eks_exports="$(command python3 "$_meeps_eks_scripts/eks_target.py" --shell)" || {
    unset _meeps_eks_scripts _meeps_eks_exports
    return 1
  }
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_SECURITY_TOKEN
  unset TF_DATA_DIR TF_WORKSPACE TF_CLI_ARGS TF_CLI_ARGS_init TF_CLI_ARGS_plan TF_CLI_ARGS_apply
  eval "$_meeps_eks_exports"
  export MEEPS_EKS_AUTO_REFRESH="${MEEPS_EKS_AUTO_REFRESH:-1}"
  export AWS_CLI_AUTO_PROMPT=off
  unset _meeps_eks_exports
fi
unset _meeps_eks_project_terminal

# Remove only the functions from the earlier version of this hook.
for _meeps_eks_client in kubectl helm; do
  _meeps_eks_function="$(typeset -f "$_meeps_eks_client" 2>/dev/null)" || _meeps_eks_function=""
  case "$_meeps_eks_function" in
    *'_MEEPS_EKS_ACCESS_SCRIPT'*'preflight'*) unset -f "$_meeps_eks_client" ;;
  esac
done

_meeps_eks_old_shim="${_MEEPS_EKS_SHIM_DIR:-}"
_MEEPS_EKS_ACCESS_SCRIPT="$_meeps_eks_scripts/eks-access.py"
_MEEPS_EKS_SHIM_DIR="$_meeps_eks_scripts/bin"
_meeps_eks_remaining="${PATH:-}"
_meeps_eks_new_path="$_MEEPS_EKS_SHIM_DIR"
while :; do
  case "$_meeps_eks_remaining" in
    *:*)
      _meeps_eks_entry="${_meeps_eks_remaining%%:*}"
      _meeps_eks_remaining="${_meeps_eks_remaining#*:}"
      _meeps_eks_more=1
      ;;
    *)
      _meeps_eks_entry="$_meeps_eks_remaining"
      _meeps_eks_more=0
      ;;
  esac
  if [ "$_meeps_eks_entry" != "$_MEEPS_EKS_SHIM_DIR" ] &&
     { [ -z "$_meeps_eks_old_shim" ] || [ "$_meeps_eks_entry" != "$_meeps_eks_old_shim" ]; }; then
    _meeps_eks_new_path="$_meeps_eks_new_path:$_meeps_eks_entry"
  fi
  [ "$_meeps_eks_more" -eq 0 ] && break
done
export PATH="$_meeps_eks_new_path"
unset _meeps_eks_scripts _meeps_eks_client _meeps_eks_function _meeps_eks_old_shim
unset _meeps_eks_remaining _meeps_eks_new_path _meeps_eks_entry _meeps_eks_more

function eks-connect {
  command python3 "$_MEEPS_EKS_ACCESS_SCRIPT" refresh "$@"
}
