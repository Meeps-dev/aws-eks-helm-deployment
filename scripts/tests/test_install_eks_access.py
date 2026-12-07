import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


INSTALLER = Path(__file__).resolve().parents[1] / "install-eks-access.py"
HOOK = Path(__file__).resolve().parents[1] / "eks-shell.sh"
SCRIPTS = HOOK.parent
spec = importlib.util.spec_from_file_location("install_eks_access", INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def copy_runtime(destination):
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HOOK, destination / HOOK.name)
    shutil.copy2(SCRIPTS / "eks-client.py", destination / "eks-client.py")
    (destination / "bin").mkdir()
    for name in ("kubectl", "helm"):
        shutil.copy2(SCRIPTS / "bin" / name, destination / "bin" / name)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = (Path(self.temporary.name) / "project with spaces").resolve()
        self.home = (Path(self.temporary.name) / "home").resolve()
        self.home.mkdir()
        self.target = {
            "account_id": "753833838884",
            "region": "eu-north-1",
            "profile": "meeps-753833838884",
            "cluster_name": "meeps-eks-helm-dev-eks",
            "context": "users-posts-app-stockholm",
            "terraform_root": ".migration/destination/infrastructure/terraform/environments/dev",
            "kubeconfig": ".migration/destination/kubeconfig",
            "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }
        self.canonical = self.root / self.target["kubeconfig"]
        self.canonical.parent.mkdir(parents=True)
        self.canonical.write_text("private-kubeconfig-value\n")
        (self.root / self.target["terraform_root"]).mkdir(parents=True)
        copy_runtime(self.root / "scripts")
        (self.root / "scripts/eks-access.py").write_text("# test placeholder\n")
        (self.root / "scripts/eks-target.json").write_text(json.dumps(self.target))

    def install(self):
        return installer.install(self.root, self.home, validate_context_fn=lambda path: None)

    def test_installs_aliases_and_preserves_shell_content_without_secrets(self):
        rc = self.home / ".zshrc"
        original = "# user configuration\nexport PRIVATE_VALUE='do-not-print'\n"
        rc.write_text(original)
        with mock.patch("builtins.print") as output:
            result = self.install()
        self.assertTrue(result["changed"])
        self.assertTrue(rc.read_text().startswith(original))
        self.assertEqual(rc.read_text().count(installer.BEGIN), 1)
        self.assertEqual((self.root / "kubeconfig-eks-helm").read_text(), self.canonical.read_text())
        self.assertEqual((self.home / ".kube/config").resolve(), self.canonical.resolve())
        self.assertFalse(Path(os.readlink(self.root / "kubeconfig-eks-helm")).is_absolute())
        self.assertEqual(stat.S_IMODE(self.canonical.stat().st_mode), 0o600)
        backup = Path(result["backup"])
        self.assertEqual((backup / "zshrc.before").read_text(), original)
        self.assertEqual(stat.S_IMODE((backup / "zshrc.before").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o700)
        self.assertNotIn("do-not-print", str(output.call_args_list))
        self.assertNotIn("private-kubeconfig-value", str(output.call_args_list))

    def test_install_is_idempotent(self):
        first = self.install()
        before = (self.home / ".zshrc").read_bytes()
        second = self.install()
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])
        self.assertIsNone(second["backup"])
        self.assertEqual((self.home / ".zshrc").read_bytes(), before)

    def legacy_config(self):
        legacy = self.root / installer.LEGACY_CANONICAL_RELATIVE
        legacy.parent.mkdir(parents=True)
        legacy.write_text("legacy-private-kubeconfig\n")
        return legacy

    def test_destination_from_tracked_config_is_selected_instead_of_legacy(self):
        legacy = self.legacy_config()
        calls = []
        result = installer.install(self.root, self.home, validate_context_fn=calls.append)
        self.assertEqual(calls, [self.canonical.resolve()])
        self.assertEqual(result["canonical"], str(self.canonical.resolve()))
        self.assertEqual(legacy.read_text(), "legacy-private-kubeconfig\n")

    def test_replaces_only_owned_source_aliases_after_backing_up_and_is_idempotent(self):
        legacy = self.legacy_config()
        root_alias = self.root / "kubeconfig-eks-helm"
        old_root_target = os.path.relpath(legacy, self.root)
        root_alias.symlink_to(old_root_target)
        default = self.home / ".kube/config"
        default.parent.mkdir()
        default.symlink_to(root_alias)
        old_default_target = os.readlink(default)
        original_write = installer.write_alias
        writes = []

        def verify_backup(path, target, previous_target=None):
            manifests = list((self.root / self.target["terraform_root"]).glob(
                ".terraform/eks-access/install-backup/*/manifest.json"
            ))
            self.assertEqual(len(manifests), 1)
            manifest = json.loads(manifests[0].read_text())
            self.assertEqual(manifest["replaced_aliases"], [
                {"path": str(root_alias), "previous_target": old_root_target},
                {"path": str(default), "previous_target": old_default_target},
            ])
            writes.append(path)
            original_write(path, target, previous_target)

        with mock.patch.object(installer, "write_alias", side_effect=verify_backup):
            result = self.install()
        self.assertEqual(writes, [root_alias, default])
        self.assertEqual(root_alias.resolve(), self.canonical.resolve())
        self.assertEqual(default.resolve(), self.canonical.resolve())
        self.assertEqual(legacy.read_text(), "legacy-private-kubeconfig\n")
        backup = Path(result["backup"])
        self.assertEqual(os.readlink(backup / "alias-0.before"), old_root_target)
        self.assertEqual(os.readlink(backup / "alias-1.before"), old_default_target)
        self.assertFalse(self.install()["changed"])

    def test_owned_alias_replacement_rolls_back_on_later_failure(self):
        legacy = self.legacy_config()
        root_alias = self.root / "kubeconfig-eks-helm"
        old_target = os.path.relpath(legacy, self.root)
        root_alias.symlink_to(old_target)
        original_write = installer.write_alias

        def fail_default(path, target, previous_target=None):
            if path == self.home / ".kube/config":
                raise OSError("test write failure")
            return original_write(path, target, previous_target)

        with mock.patch.object(installer, "write_alias", side_effect=fail_default):
            with self.assertRaises(OSError):
                self.install()
        self.assertEqual(os.readlink(root_alias), old_target)
        self.assertEqual(root_alias.resolve(), legacy.resolve())
        self.assertFalse((self.home / ".kube/config").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_unrelated_default_symlink_and_source_project_alias_are_preserved(self):
        legacy = self.legacy_config()
        root_alias = self.root / "kubeconfig-eks-helm"
        root_alias.symlink_to(legacy)
        other = self.home / "unrelated-kubeconfig"
        other.write_text("other-cluster\n")
        default = self.home / ".kube/config"
        default.parent.mkdir()
        default.symlink_to(other)
        with self.assertRaises(installer.InstallationError):
            self.install()
        self.assertEqual(root_alias.resolve(), legacy.resolve())
        self.assertEqual(default.resolve(), other.resolve())
        self.assertEqual(other.read_text(), "other-cluster\n")
        self.assertFalse((self.home / ".zshrc").exists())

    def test_missing_destination_config_does_not_fall_back_to_source(self):
        self.legacy_config()
        (self.root / "scripts/eks-target.json").unlink()
        with self.assertRaises(installer.InstallationError):
            self.install()
        self.assertFalse((self.root / "kubeconfig-eks-helm").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_default_context_check_uses_configured_destination_context(self):
        completed = subprocess.CompletedProcess([], 0, stdout=self.target["context"] + "\n", stderr="")
        with mock.patch.object(installer.subprocess, "run", return_value=completed) as run:
            installer.install(self.root, self.home)
        self.assertEqual(run.call_args.args[0], [
            "kubectl", "--kubeconfig", str(self.canonical.resolve()), "config", "current-context",
        ])

    def test_conflicting_default_config_is_not_overwritten(self):
        default = self.home / ".kube/config"
        default.parent.mkdir()
        default.write_text("other-cluster\n")
        with self.assertRaises(installer.InstallationError):
            self.install()
        self.assertEqual(default.read_text(), "other-cluster\n")
        self.assertFalse((self.root / "kubeconfig-eks-helm").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_conflicting_project_alias_is_not_replaced(self):
        other = self.root / "other-kubeconfig"
        other.write_text("other\n")
        alias = self.root / "kubeconfig-eks-helm"
        alias.symlink_to(other)
        with self.assertRaises(installer.InstallationError):
            self.install()
        self.assertEqual(alias.resolve(), other.resolve())

    def test_malformed_hook_does_not_create_aliases(self):
        rc = self.home / ".zshrc"
        rc.write_text(installer.BEGIN + "\n")
        with self.assertRaises(installer.InstallationError):
            self.install()
        self.assertEqual(rc.read_text(), installer.BEGIN + "\n")
        self.assertFalse((self.root / "kubeconfig-eks-helm").exists())

    def test_shell_text_around_existing_hook_is_preserved(self):
        rc = self.home / ".zshrc"
        rc.write_text("# before\n" + installer.BEGIN + "\nold-hook\n" + installer.END + "\n# after\n")
        self.install()
        current = rc.read_text()
        self.assertTrue(current.startswith("# before\n"))
        self.assertTrue(current.endswith("# after\n"))
        self.assertNotIn("old-hook", current)

    def test_local_context_validation_precedes_changes(self):
        def reject(path):
            raise installer.InstallationError("wrong context")
        with self.assertRaises(installer.InstallationError):
            installer.install(self.root, self.home, validate_context_fn=reject)
        self.assertFalse((self.root / "kubeconfig-eks-helm").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_failed_alias_creation_rolls_back_only_its_own_changes(self):
        rc = self.home / ".zshrc"
        rc.write_text("# existing configuration\n")
        original_mode = stat.S_IMODE(self.canonical.stat().st_mode)
        original_symlink = Path.symlink_to

        def fail_default(path, target, *args, **kwargs):
            if path.name == "config" and path.parent.name == ".kube":
                raise OSError("test write failure")
            return original_symlink(path, target, *args, **kwargs)

        with mock.patch.object(Path, "symlink_to", new=fail_default):
            with self.assertRaises(OSError):
                self.install()
        self.assertFalse((self.root / "kubeconfig-eks-helm").is_symlink())
        self.assertEqual(rc.read_text(), "# existing configuration\n")
        self.assertEqual(stat.S_IMODE(self.canonical.stat().st_mode), original_mode)

    def test_context_validation_does_not_expose_unexpected_output(self):
        completed = subprocess.CompletedProcess([], 1, stdout="private-value", stderr="private-value")
        with mock.patch.object(installer.subprocess, "run", return_value=completed):
            with self.assertRaises(installer.InstallationError) as error:
                installer.validate_context(self.canonical)
        self.assertNotIn("private-value", str(error.exception))


class ShellHookTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "project with spaces"
        self.hook = self.root / "scripts/eks-shell.sh"
        copy_runtime(self.hook.parent)
        self.shim = self.hook.parent / "bin"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.log"
        self.access = self.hook.parent / "eks-access.py"
        self.access.write_text('''import json, os, signal, sys, time
def log(kind, args):
    with open(os.environ["TEST_LOG"], "a") as stream:
        stream.write(json.dumps({"kind": kind, "args": args, "path": os.environ["PATH"]}) + "\\n")
def stop(signum, frame):
    time.sleep(0.05)
    log("cleanup", [signum])
    sys.exit(128 + signum)
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
log("preflight", sys.argv[1:])
if os.environ.get("WAIT_PREFLIGHT"):
    while True:
        time.sleep(0.05)
sys.exit(int(os.environ.get("PREFLIGHT_STATUS", "0")))
''')
        for name in ("kubectl", "helm"):
            path = self.bin / name
            path.write_text(f'''#!{sys.executable}
import json, os, sys
with open(os.environ["TEST_LOG"], "a") as stream:
    stream.write(json.dumps({{"kind": "{name}", "args": sys.argv[1:], "path": os.environ["PATH"]}}) + "\\n")
print("{'KUBE_RESULT' if name == 'kubectl' else 'HELM_RESULT'}")
sys.exit(int(os.environ.get("CLIENT_STATUS", "0")))
''')
            path.chmod(0o755)

    def environment(self, **extra):
        return dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"], TEST_LOG=str(self.log), **extra)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def run_shell(self, shell, command, **extra):
        return subprocess.run([shell, "-c", 'source "$1"; ' + command, "test", str(self.hook)], env=self.environment(**extra), capture_output=True, text=True, timeout=10)

    def test_hook_is_quiet_and_preserves_arguments_in_bash_and_zsh(self):
        for shell in ("bash", "zsh"):
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell):
                self.log.unlink(missing_ok=True)
                result = self.run_shell(shell, 'kubectl get pods --context "other context"')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "KUBE_RESULT\n")
                calls = self.calls()
                self.assertEqual([call["kind"] for call in calls], ["preflight", "kubectl"])
                arguments = ["get", "pods", "--context", "other context"]
                self.assertEqual(calls[0]["args"], ["preflight", "--client", "kubectl", "--", *arguments])
                self.assertEqual(calls[1]["args"], arguments)
                self.assertNotIn(str(self.shim), calls[0]["path"].split(os.pathsep))
                self.assertEqual(calls[1]["path"].split(os.pathsep)[0], str(self.shim))

    def test_failed_preflight_blocks_client(self):
        result = self.run_shell("bash", "kubectl get nodes", PREFLIGHT_STATUS="12")
        self.assertEqual(result.returncode, 12)
        self.assertEqual(result.stdout, "")
        self.assertEqual([call["kind"] for call in self.calls()], ["preflight"])

    def test_helm_preserves_client_exit_status(self):
        result = self.run_shell("bash", "helm list", CLIENT_STATUS="7")
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, "HELM_RESULT\n")

    def test_explicit_connect_calls_refresh(self):
        result = self.run_shell("zsh" if shutil.which("zsh") else "bash", "eks-connect")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[0]["args"], ["refresh"])

    def test_source_is_quiet_and_idempotent_in_bash_and_zsh(self):
        for shell in ("bash", "zsh"):
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell):
                result = self.run_shell(shell, 'source "$1"; printf "%s" "$PATH"')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.split(os.pathsep).count(str(self.shim)), 1)
                self.assertFalse(self.log.exists())

    def test_python_subprocesses_use_same_preflight(self):
        environment = self.environment()
        environment["PATH"] = str(self.shim) + os.pathsep + environment["PATH"]
        result = subprocess.run(
            [sys.executable, "-c", "import subprocess; subprocess.run(['kubectl', 'get', 'nodes', '--context', 'other context'], check=True)"],
            env=environment, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "KUBE_RESULT\n")
        self.assertEqual([call["kind"] for call in self.calls()], ["preflight", "kubectl"])
        self.assertEqual(self.calls()[1]["args"][-1], "other context")

    def test_old_managed_functions_are_removed_without_double_preflight(self):
        command = 'function kubectl { command python3 "$_MEEPS_EKS_ACCESS_SCRIPT" preflight --client kubectl -- "$@"; }; source "$1"; kubectl version --client'
        result = self.run_shell("bash", command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["kind"] for call in self.calls()], ["preflight", "kubectl"])

    def test_unrelated_user_function_is_preserved(self):
        result = self.run_shell("bash", 'function kubectl { printf "CUSTOM"; }; source "$1"; kubectl')
        self.assertEqual(result.stdout, "CUSTOM")
        self.assertFalse(self.log.exists())

    def test_termination_waits_for_helper_cleanup(self):
        environment = self.environment(WAIT_PREFLIGHT="1")
        environment["PATH"] = str(self.shim) + os.pathsep + environment["PATH"]
        process = subprocess.Popen([str(self.shim / "kubectl"), "get", "nodes"], env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 5
            while not self.log.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(self.log.exists(), "preflight did not start")
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=5)
            self.assertEqual(process.returncode, 143, stderr)
            self.assertEqual(stdout, "")
            self.assertEqual([call["kind"] for call in self.calls()], ["preflight", "cleanup"])
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


if __name__ == "__main__":
    unittest.main()
