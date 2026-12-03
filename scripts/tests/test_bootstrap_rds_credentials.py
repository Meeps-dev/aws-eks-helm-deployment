"""Offline tests for regional TLS and database bootstrap target isolation."""

import ast
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, unquote, urlsplit

SCRIPT = Path(__file__).resolve().parents[1] / "bootstrap-rds-credentials.py"
SPEC = importlib.util.spec_from_file_location("bootstrap_rds_under_test", SCRIPT)
BOOTSTRAP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BOOTSTRAP)

ACCOUNT = "123456789012"
REGION = "eu-north-1"
CA_FILE = "/mnt/rds-ca/eu-north-1-bundle.pem"
ENDPOINT = "https://destination.example.eks.amazonaws.com"
TARGET = {
    "account_id": ACCOUNT, "region": REGION, "profile": "test-destination",
    "cluster_name": "meeps-eks-helm-dev-eks", "context": "destination",
    "terraform_root": Path("/unused/terraform"), "kubeconfig": Path("/unused/kubeconfig"),
    "ca_file": CA_FILE,
}
MARKERS = (
    "DATABASE_ROLE_INITIALIZATION_PASSED\n"
    "VERIFIED_TLS_CONNECTION_PASSED\n"
    "MIGRATION_PERMISSION_PROBE_PASSED"
)


def secret_arn(name, region=REGION, account=ACCOUNT):
    return f"arn:aws:secretsmanager:{region}:{account}:secret:{name}-abcdef"


def kubeconfig(region=REGION, account=ACCOUNT):
    name = f"arn:aws:eks:{region}:{account}:cluster/meeps-eks-helm-dev-eks"
    return {
        "clusters": [{"name": name, "cluster": {"server": ENDPOINT}}],
        "contexts": [{"name": "destination", "context": {"cluster": name}}],
    }


class TargetGuardTests(unittest.TestCase):
    def validate(self, **changes):
        arguments = {
            "admin_arn": secret_arn("administrator"),
            "app_arn": secret_arn("application"),
            "caller": {"Account": ACCOUNT},
            "kubeconfig": kubeconfig(),
            "configured_target": TARGET,
            "cluster": {"arn": f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{TARGET['cluster_name']}",
                        "name": TARGET["cluster_name"], "endpoint": ENDPOINT},
        }
        arguments.update(changes)
        return BOOTSTRAP.validate_target(**arguments)

    def test_accepts_matching_destination_with_a_context_alias(self):
        self.assertEqual(self.validate(), REGION)

    def test_rejects_mismatched_secrets_and_identity(self):
        for changes in [
            {"admin_arn": secret_arn("application")},
            {"admin_arn": secret_arn("administrator", region="eu-west-2")},
            {"admin_arn": secret_arn("administrator", account="999999999999")},
            {"caller": {"Account": "999999999999"}},
            {"kubeconfig": kubeconfig(region="eu-west-2")},
            {"kubeconfig": kubeconfig(account="999999999999")},
            {"kubeconfig": {"clusters": [], "contexts": []}},
        ]:
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                self.validate(**changes)

    def test_rejects_context_cluster_mismatch(self):
        selected = kubeconfig()
        selected["contexts"][0]["context"]["cluster"] = "another-cluster"
        with self.assertRaises(RuntimeError):
            self.validate(kubeconfig=selected)

    def test_rejects_another_cluster_in_the_same_account_and_region(self):
        selected = kubeconfig()
        different = selected["clusters"][0]["name"].replace("meeps-eks-helm-dev-eks", "another-cluster")
        selected["clusters"][0]["name"] = different
        selected["contexts"][0]["context"]["cluster"] = different
        with self.assertRaises(RuntimeError):
            self.validate(kubeconfig=selected)

    def test_rejects_matching_secret_identity_outside_the_configured_account(self):
        selected = kubeconfig(account="999999999999")
        with self.assertRaises(RuntimeError):
            self.validate(admin_arn=secret_arn("administrator", account="999999999999"),
                          app_arn=secret_arn("application", account="999999999999"),
                          caller={"Account": "999999999999"}, kubeconfig=selected)

    def test_rejects_forged_kubeconfig_arn_with_a_different_server(self):
        selected = kubeconfig()
        selected["clusters"][0]["cluster"]["server"] = "https://unrelated.example.eks.amazonaws.com"
        with self.assertRaises(RuntimeError):
            self.validate(kubeconfig=selected)

    def test_requires_complete_secret_arns(self):
        for value in [
            "application", "", "arn:aws:secretsmanager:eu-north-1:123:secret:app",
            "arn:aws:iam:eu-north-1:123456789012:secret:app",
            "arn:aws:secretsmanager:eu-north-1:123456789012:secret:",
        ]:
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                BOOTSTRAP.secret_target(value)


class RegionalTlsTests(unittest.TestCase):
    def test_ca_must_be_a_pem_in_the_pod_mount(self):
        self.assertEqual(BOOTSTRAP.validate_ca_file(CA_FILE), CA_FILE)
        for value in [
            "", "eu-north-1-bundle.pem", "/etc/passwd", "/mnt/rds-ca/../other.pem",
            "/mnt/rds-ca/cert.txt", "/mnt/rds-ca/cert\n.pem",
        ]:
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                BOOTSTRAP.validate_ca_file(value)

    def test_database_url_preserves_password_and_selected_ca(self):
        password = "example:@/?%pass"
        parsed = urlsplit(BOOTSTRAP.database_url("database.example", 5432, password, CA_FILE))
        self.assertEqual(unquote(parsed.password), password)
        self.assertEqual(parsed.hostname, "database.example")
        self.assertEqual(parse_qs(parsed.query), {
            "sslmode": ["verify-full"], "sslrootcert": [CA_FILE],
        })

    def test_remote_connection_uses_selected_ca(self):
        driver = ModuleType("psycopg2")
        driver.connect = Mock(side_effect=RuntimeError("offline test stops before connection"))
        extensions = ModuleType("psycopg2.extensions")
        extensions.encrypt_password = Mock()
        payload = {
            "host": "database.example", "port": 5432, "ca_file": CA_FILE,
            "admin": {"username": "example", "password": "example"},
        }
        with patch.dict(sys.modules, {"psycopg2": driver, "psycopg2.extensions": extensions}), \
                patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            exec(BOOTSTRAP.REMOTE, {})  # noqa: S102 -- exercise trusted application bootstrap code.
        self.assertEqual(driver.connect.call_args.kwargs["sslrootcert"], CA_FILE)
        self.assertEqual(driver.connect.call_args.kwargs["sslmode"], "verify-full")

    def test_optimized_embedded_bootstrap_still_rejects_plaintext_connection(self):
        driver = ModuleType("psycopg2")
        connection = Mock()
        connection.info = SimpleNamespace(ssl_in_use=False)
        driver.connect = Mock(return_value=connection)
        extensions = ModuleType("psycopg2.extensions")
        extensions.encrypt_password = Mock()
        payload = {"host": "database.example", "port": 5432, "ca_file": CA_FILE,
                   "admin": {"username": "example", "password": "example"}}
        with patch.dict(sys.modules, {"psycopg2": driver, "psycopg2.extensions": extensions}), \
                patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            exec(compile(BOOTSTRAP.REMOTE, "bootstrap-remote", "exec", optimize=2), {})  # noqa: S102 -- optimization regression for trusted code.
        connection.cursor.assert_not_called()
        extensions.encrypt_password.assert_not_called()

    def test_no_safety_assertions_disappear_under_optimization(self):
        self.assertFalse(any(isinstance(node, ast.Assert) for node in ast.walk(ast.parse(SCRIPT.read_text()))))
        self.assertFalse(any(isinstance(node, ast.Assert) for node in ast.walk(ast.parse(BOOTSTRAP.REMOTE))))

    def test_selected_target_replaces_stale_shell_credentials_and_access_overrides(self):
        stale = {"AWS_ACCESS_KEY_ID": "private", "AWS_SECRET_ACCESS_KEY": "private",
                 "AWS_SESSION_TOKEN": "private", "TF_DATA_DIR": "/source/.terraform",
                 "TF_WORKSPACE": "source", "TF_CLI_ARGS_plan": "private",
                 "MEEPS_EKS_EXPECTED_ACCOUNT": "999999999999", "MEEPS_EKS_REGION": "eu-west-2"}
        with patch.dict(os.environ, stale, clear=True), patch.object(BOOTSTRAP, "ACTIVE_TARGET", TARGET):
            environment = BOOTSTRAP.command_environment()
            self.assertEqual(os.environ, stale)
        self.assertEqual(environment["AWS_PROFILE"], TARGET["profile"])
        self.assertEqual(environment["MEEPS_EKS_EXPECTED_ACCOUNT"], ACCOUNT)
        self.assertEqual(environment["MEEPS_EKS_REGION"], REGION)
        self.assertEqual(environment["KUBECONFIG"], str(TARGET["kubeconfig"]))
        for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                     "TF_DATA_DIR", "TF_WORKSPACE", "TF_CLI_ARGS_plan"):
            self.assertNotIn(name, environment)

    def test_secret_read_uses_arn_region(self):
        with patch.object(BOOTSTRAP, "aws", return_value='{"database_url": "NOT_CONFIGURED"}') as aws:
            BOOTSTRAP.read_secret(secret_arn("application"))
        self.assertEqual(aws.call_args.kwargs["region"], REGION)


class BootstrapPreflightTests(unittest.TestCase):
    def prepare_metadata(self, directory, region):
        (directory / "rds.json").write_text(json.dumps({
            "address": "database.example", "port": 5432,
            "database_name": "users_posts", "publicly_accessible": False,
        }))
        (directory / "identity.json").write_text(json.dumps({
            "secret_arn": secret_arn("application", region=region),
        }))
        (directory / "master-secret-arn.txt").write_text(secret_arn("administrator", region=region))

    def run_bootstrap(self, directory, region, ca_env=None, ca_cli=None, caller_account=ACCOUNT, initialized_url=None):
        argv = [str(directory)]
        if ca_cli is not None:
            argv.extend(["--ca-file", ca_cli])
        environment = {} if ca_env is None else {"MEEPS_RDS_CA_FILE": ca_env}

        def aws(*args, **kwargs):
            if args[:2] == ("sts", "get-caller-identity"):
                return json.dumps({"Account": caller_account})
            if args[:2] == ("eks", "describe-cluster"):
                return json.dumps({"cluster": {
                    "arn": f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{TARGET['cluster_name']}",
                    "name": TARGET["cluster_name"], "endpoint": ENDPOINT,
                }})
            return "{}"

        current = {"database_url": initialized_url or "NOT_CONFIGURED"}
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, environment, clear=True))
            stack.enter_context(patch.object(BOOTSTRAP, "ACTIVE_TARGET", None))
            stack.enter_context(patch.object(BOOTSTRAP, "load_target", return_value=dict(TARGET)))
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(redirect_stderr(io.StringIO()))
            aws_mock = stack.enter_context(patch.object(BOOTSTRAP, "aws", side_effect=aws))
            stack.enter_context(patch.object(BOOTSTRAP, "run", return_value=json.dumps(kubeconfig(region=region))))
            secret_mock = stack.enter_context(patch.object(BOOTSTRAP, "read_secret", side_effect=[
                current, {"username": "meeps_admin", "password": "example"},
            ]))
            process_mock = stack.enter_context(patch.object(BOOTSTRAP.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 0, MARKERS, ""),
            ]))
            try:
                BOOTSTRAP.main(argv)
            except SystemExit as error:
                return error.code, aws_mock, secret_mock, process_mock
        return 0, aws_mock, secret_mock, process_mock

    def test_configured_stockholm_default_and_env_and_cli_override(self):
        alternative = "/mnt/rds-ca/global-bundle.pem"
        for region, ca_env, ca_cli, expected in [
            (REGION, None, None, CA_FILE),
            (REGION, alternative, None, alternative),
            (REGION, alternative, CA_FILE, CA_FILE),
        ]:
            with self.subTest(region=region, ca_env=ca_env, ca_cli=ca_cli), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                self.prepare_metadata(directory, region)
                code, aws, _, process = self.run_bootstrap(directory, region, ca_env, ca_cli)
                self.assertEqual(code, 0)
                payload = json.loads(process.call_args.kwargs["input"])
                self.assertEqual(payload["ca_file"], expected)
                write = aws.call_args
                self.assertEqual(write.args[:2], ("secretsmanager", "put-secret-value"))
                self.assertEqual(write.kwargs["region"], region)
                url = json.loads(write.kwargs["payload"])["database_url"]
                self.assertEqual(parse_qs(urlsplit(url).query)["sslrootcert"], [expected])

    def test_wrong_account_stops_before_secret_read_or_database_exec(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.prepare_metadata(directory, REGION)
            code, aws, secret, process = self.run_bootstrap(
                directory, REGION, ca_env=CA_FILE, caller_account="999999999999",
            )
        self.assertEqual(code, 1)
        secret.assert_not_called()
        self.assertEqual(process.call_count, 1)  # CLI-history check only.
        self.assertEqual(aws.call_count, 1)  # Identity read only.

    def test_wrong_metadata_region_stops_before_aws_or_secret_reads(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.prepare_metadata(directory, "eu-west-2")
            code, aws, secret, process = self.run_bootstrap(directory, "eu-west-2")
        self.assertEqual(code, 1)
        aws.assert_not_called()
        secret.assert_not_called()
        self.assertEqual(process.call_count, 1)

    def test_initialized_secret_is_not_rotated(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.prepare_metadata(directory, REGION)
            url = BOOTSTRAP.database_url("database.example", 5432, "example", CA_FILE)
            code, aws, secret, process = self.run_bootstrap(
                directory, REGION, ca_env=CA_FILE, initialized_url=url,
            )
        self.assertEqual(code, 0)
        self.assertEqual(secret.call_count, 1)
        self.assertEqual(process.call_count, 1)
        self.assertEqual(aws.call_count, 2)


if __name__ == "__main__":
    unittest.main()
