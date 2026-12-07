"""Exercise shell entrypoints and their account guards with offline CLI doubles."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]
ACCOUNT = "753833838884"
REGION = "eu-north-1"
CLUSTER = "meeps-eks-helm-dev-eks"
ARN = f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{CLUSTER}"


class ShellEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project with spaces"
        scripts = self.root / "scripts"
        (scripts / "bin").mkdir(parents=True)
        for name in ["eks-env.sh", "load-eks-context.sh", "eks-shell.sh", "eks-client.py", "eks_target.py"]:
            shutil.copyfile(SCRIPTS / name, scripts / name)
        for name in ["kubectl", "helm"]:
            shutil.copyfile(SCRIPTS / "bin" / name, scripts / "bin" / name)
            (scripts / "bin" / name).chmod(0o755)
        (scripts / "eks-access.py").write_text("raise SystemExit(0)\n")
        tf = self.root / ".migration/destination/terraform"
        tf.mkdir(parents=True)
        kube = self.root / ".migration/destination/kubeconfig"
        kube.write_text("offline fixture")
        (scripts / "eks-target.json").write_text(json.dumps({
            "account_id": ACCOUNT, "region": REGION, "profile": "meeps-753833838884",
            "cluster_name": CLUSTER, "context": "users-posts-app-stockholm",
            "terraform_root": str(tf.relative_to(self.root)),
            "kubeconfig": str(kube.relative_to(self.root)),
            "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }))
        helm_dir = self.root / "helm/platform/aws-load-balancer-controller"
        helm_dir.mkdir(parents=True)
        (helm_dir / "versions.env").write_text("LBC_CHART_VERSION=3.6.3\nLBC_APP_VERSION=v3.6.3\n")
        self.bin = self.root / "test-bin"
        self.bin.mkdir()
        self.log = self.root / "calls.jsonl"
        fixture = '''import json, os, sys
name=os.path.basename(sys.argv[0]); args=sys.argv[1:]
with open(os.environ['TEST_CALLS'],'a') as stream:stream.write(json.dumps([name,args])+'\\n')
account='753833838884'; region='eu-north-1'; cluster='meeps-eks-helm-dev-eks'
arn=f'arn:aws:eks:{region}:{account}:cluster/{cluster}'
endpoint='https://expected.eks.example.invalid'
if name=='kubectl':
    if 'current-context' in args:print(os.environ.get('TEST_CONTEXT','users-posts-app-stockholm'))
    elif any('jsonpath=' in value for value in args):print(arn)
    else:print(json.dumps({'clusters':[{'name':arn,'cluster':{'server':os.environ.get('TEST_SERVER',endpoint)}}]}))
elif name=='aws':
    if args[0]=='sts':print(json.dumps({'Account':os.environ.get('TEST_ACCOUNT',account)}))
    else:print(json.dumps({'cluster':{'arn':arn,'endpoint':endpoint}}))
elif name=='terraform':
    print(json.dumps({'eks_cluster':{'value':{'arn':arn}},'network':{'value':{'vpc_id':'vpc-0123'}},'load_balancer_controller':{'value':{'role_arn':f'arn:aws:iam::{account}:role/meeps-eks-helm-dev-lbc-role'}}}))
'''
        for name in ["kubectl", "aws", "terraform"]:
            p = self.bin / name
            p.write_text(f"#!{sys.executable}\n" + fixture)
            p.chmod(0o755)

    def run_shell(self, shell, script="eks-env.sh", **extra):
        environment = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                           TEST_CALLS=str(self.log), AWS_PROFILE="retired", AWS_REGION="eu-west-2",
                           AWS_SECRET_ACCESS_KEY="offline-only", **extra)
        for key in list(environment):
            if key.startswith("MEEPS_EKS_"):
                environment.pop(key)
        command = 'source "$1" || exit $?; printf "SELECTED:%s:%s:%s\\n" "$AWS_PROFILE" "$AWS_REGION" "${AWS_SECRET_ACCESS_KEY-unset}"'
        return subprocess.run([shell, "-c", command, "test", str(self.root / "scripts" / script)],
                              cwd=self.temp.name, env=environment, capture_output=True, text=True, timeout=20)

    def test_bash_and_zsh_restore_destination_from_any_directory_without_aws_reads(self):
        for shell in ["bash", "zsh"]:
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell):
                self.log.unlink(missing_ok=True)
                result = self.run_shell(shell)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("SELECTED:meeps-753833838884:eu-north-1:unset", result.stdout)
                calls = [json.loads(line) for line in self.log.read_text().splitlines()]
                self.assertTrue(all(call[0] == "kubectl" for call in calls))

    def test_environment_rejects_another_context(self):
        result = self.run_shell("bash", TEST_CONTEXT="retired-context")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected destination", result.stderr)

    def test_context_loader_checks_account_before_state_or_cluster_reads(self):
        result = self.run_shell("bash", "load-eks-context.sh", TEST_ACCOUNT="169344407463")
        self.assertNotEqual(result.returncode, 0)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        remote = [call for call in calls if call[0] != "kubectl"]
        self.assertEqual([call[0] for call in remote], ["aws"])
        self.assertEqual(remote[0][1][0], "sts")

    def test_context_loader_rejects_wrong_server_and_accepts_verified_target(self):
        bad = self.run_shell("bash", "load-eks-context.sh", TEST_SERVER="https://wrong.invalid")
        self.assertNotEqual(bad.returncode, 0)
        good = self.run_shell("zsh" if shutil.which("zsh") else "bash", "load-eks-context.sh")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("EKS_CONTEXT_LOADED", good.stdout)


if __name__ == "__main__":
    unittest.main()
