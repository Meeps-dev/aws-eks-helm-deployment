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
