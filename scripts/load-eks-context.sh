# Source this file to restore and verify the configured destination context.

if [ -n "${ZSH_VERSION:-}" ]; then
  _meeps_context_file="${(%):-%x}"
elif [ -n "${BASH_VERSION:-}" ]; then
  _meeps_context_file="${BASH_SOURCE[0]}"
else
  printf '%s\n' 'Source scripts/load-eks-context.sh from Bash or zsh.' >&2
  return 1
fi

_meeps_load_context() {
  local project_root exports
  project_root="$(cd "$(dirname "$_meeps_context_file")/.." && pwd)" || return 1
  . "$project_root/scripts/eks-env.sh" || return 1
  . "$LBC_HELM_DIR/versions.env" || return 1
  export LBC_CHART_VERSION LBC_APP_VERSION
  exports="$(command python3 - "$project_root" <<'PY'
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

root = Path(sys.argv[1])
account = os.environ['MEEPS_EKS_EXPECTED_ACCOUNT']
region = os.environ['AWS_REGION']
cluster_name = os.environ['CLUSTER_NAME']
expected_arn = f'arn:aws:eks:{region}:{account}:cluster/{cluster_name}'

def read(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f'{command[0]} verification failed; check credentials or connectivity')
    return json.loads(result.stdout)

def aws(*args):
    return read(['aws', *args, '--profile', os.environ['AWS_PROFILE'], '--region', region,
                 '--output', 'json', '--no-cli-pager', '--cli-connect-timeout', '10', '--cli-read-timeout', '20'])

try:
    if aws('sts', 'get-caller-identity')['Account'] != account:
        raise RuntimeError('AWS credentials do not match the configured destination account')
    outputs = read(['terraform', '-chdir=' + os.environ['TF_ROOT'], 'output', '-json'])
    cluster = aws('eks', 'describe-cluster', '--name', cluster_name)['cluster']
    config = read(['kubectl', '--kubeconfig', os.environ['KUBECONFIG'], 'config', 'view', '--minify', '-o', 'json'])
    if (outputs['eks_cluster']['value']['arn'] != expected_arn or cluster['arn'] != expected_arn
            or len(config.get('clusters', [])) != 1
            or config['clusters'][0]['name'] != expected_arn
            or config['clusters'][0]['cluster']['server'] != cluster['endpoint']):
        raise RuntimeError('AWS, Terraform state and kubeconfig must identify the same destination cluster')
    vpc = outputs['network']['value']['vpc_id']
    role = outputs['load_balancer_controller']['value']['role_arn']
    expected_role = f"arn:aws:iam::{account}:role/{os.environ['LBC_ROLE_NAME']}"
    if not re.fullmatch(r'vpc-[0-9a-f]+', vpc) or role != expected_role:
        raise RuntimeError('Controller metadata does not match the configured destination')
    for key, value in {'VPC_ID': vpc, 'LBC_ROLE_ARN': role,
                       'AWS_ENDPOINT': cluster['endpoint'], 'KUBE_ENDPOINT': cluster['endpoint']}.items():
        print(f'export {key}={shlex.quote(value)}')
except (RuntimeError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
    print(f'EKS context verification failed: {exc}', file=sys.stderr)
    sys.exit(1)
PY
)" || return 1
  eval "$exports"
  printf '%s\n' 'EKS_CONTEXT_LOADED'
}

if _meeps_load_context; then
  unset -f _meeps_load_context
  unset _meeps_context_file
else
  unset -f _meeps_load_context
  unset _meeps_context_file
  return 1
fi
