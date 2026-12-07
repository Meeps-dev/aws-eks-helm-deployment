"""Safety checks for the EKS endpoint allowlist updater; no AWS calls."""

import copy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "eks-access.py"
SPEC = importlib.util.spec_from_file_location("eks_access_under_test", SCRIPT)
ACCESS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ACCESS
SPEC.loader.exec_module(ACCESS)

ADDRESS = "module.eks_control_plane.aws_eks_cluster.this"
CLUSTER_NAME = "meeps-eks-helm-dev-eks"
ARN = f"arn:aws:eks:eu-north-1:753833838884:cluster/{CLUSTER_NAME}"
OLD_CIDR = "102.88.111.163/32"
NEW_CIDR = "102.88.101.77/32"
OTHER_CIDR = "1.1.1.1/32"


def cluster_values(cidrs):
    return {
        "arn": ARN,
        "name": CLUSTER_NAME,
        "id": CLUSTER_NAME,
        "region": "eu-north-1",
        "role_arn": "arn:aws:iam::753833838884:role/meeps-eks-helm-dev-cluster-role",
        "version": "1.36",
        "tags": {"Name": CLUSTER_NAME, "purpose": "kubernetes-control-plane"},
        "vpc_config": [{
            "endpoint_public_access": True,
            "endpoint_private_access": True,
            "public_access_cidrs": list(cidrs),
            "subnet_ids": ["subnet-private-a", "subnet-private-b"],
            "security_group_ids": [],
            "cluster_security_group_id": "sg-cluster",
            "vpc_id": "vpc-cluster",
        }],
    }


def safe_plan():
    return {
        "format_version": "1.2",
        "terraform_version": "1.15.0",
        "applyable": True,
        # Terraform reports all targeted plans incomplete, even safe repairs.
        "complete": False,
        "errored": False,
        "resource_changes": [{
            "address": ADDRESS,
            "module_address": "module.eks_control_plane",
            "mode": "managed",
            "type": "aws_eks_cluster",
            "name": "this",
            "provider_name": "registry.terraform.io/hashicorp/aws",
            "change": {
                "actions": ["update"],
                "before": cluster_values([OLD_CIDR]),
                "after": cluster_values([NEW_CIDR]),
                "after_unknown": {},
                "before_sensitive": {},
                "after_sensitive": {},
            },
        }],
    }


class EndpointPlanSafetyTests(unittest.TestCase):
    def setUp(self):
        self.plan = safe_plan()
        self.resource = self.plan["resource_changes"][0]
        self.change = self.resource["change"]

    def validate(self):
        return ACCESS.validate_endpoint_plan(self.plan, ARN, [NEW_CIDR])

    def assert_rejected(self):
        with self.assertRaises(ACCESS.AccessError):
            self.validate()

    def test_allows_exact_endpoint_cidr_update(self):
        original = copy.deepcopy(self.plan)
        self.assertIs(self.validate(), True)
        self.assertEqual(self.plan, original, "Validation must not rewrite the plan")

    def test_empty_plan_has_no_managed_mutation(self):
        self.plan["resource_changes"] = []
        self.plan["applyable"] = False
        self.assertIs(self.validate(), False)

    def test_managed_noop_and_data_reads_are_allowed(self):
        self.plan["resource_changes"].extend([
            {
                "address": "module.network.aws_vpc.this",
                "mode": "managed",
                "type": "aws_vpc",
                "provider_name": "registry.terraform.io/hashicorp/aws",
                "change": {"actions": ["no-op"], "before": {"id": "vpc-cluster"},
                           "after": {"id": "vpc-cluster"}, "after_unknown": {}},
            },
            {
                "address": "data.aws_caller_identity.current",
                "mode": "data",
                "type": "aws_caller_identity",
                "provider_name": "registry.terraform.io/hashicorp/aws",
                "change": {"actions": ["read"], "before": None,
                           "after": {}, "after_unknown": {"account_id": True}},
            },
        ])
        self.assertIs(self.validate(), True)

    def test_target_noop_returns_false(self):
        self.change["actions"] = ["no-op"]
        self.change["before"] = cluster_values([NEW_CIDR])
        self.plan["applyable"] = False
        self.assertIs(self.validate(), False)

    def test_rejects_other_managed_mutations(self):
        for resource_type, actions in [
            ("aws_iam_role", ["create"]),
            ("aws_security_group", ["update"]),
            ("aws_eks_node_group", ["update"]),
            ("aws_iam_role_policy_attachment", ["delete", "create"]),
        ]:
            with self.subTest(resource_type=resource_type, actions=actions):
                self.plan = safe_plan()
                self.plan["resource_changes"].append({
                    "address": f"module.other.{resource_type}.dangerous",
                    "mode": "managed",
                    "type": resource_type,
                    "provider_name": "registry.terraform.io/hashicorp/aws",
                    "change": {"actions": actions, "before": {}, "after": {},
                               "after_unknown": {}},
                })
                self.assert_rejected()

    def test_rejects_wrong_address_provider_or_type(self):
        for field, value in [
            ("address", "module.other.aws_eks_cluster.this"),
            ("provider_name", "example.com/untrusted/aws"),
            ("type", "aws_security_group"),
            ("mode", "data"),
        ]:
            with self.subTest(field=field):
                self.plan = safe_plan()
                self.plan["resource_changes"][0][field] = value
                self.assert_rejected()

    def test_rejects_wrong_cluster_identity(self):
        for side in ("before", "after"):
            for field, value in [
                ("arn", ARN.replace("753833838884", "123456789012")),
                ("name", "another-cluster"),
                ("region", "us-east-1"),
            ]:
                with self.subTest(side=side, field=field):
                    self.plan = safe_plan()
                    self.plan["resource_changes"][0]["change"][side][field] = value
                    self.assert_rejected()

    def test_rejects_unknown_target_values(self):
        for unknown in [{"id": True}, {"vpc_config": [{"public_access_cidrs": True}]}]:
            with self.subTest(unknown=unknown):
                self.change["after_unknown"] = unknown
                self.assert_rejected()

    def test_rejects_public_or_private_endpoint_flag_changes(self):
        for side in ("before", "after"):
            for flag in ("endpoint_private_access", "endpoint_public_access"):
                with self.subTest(side=side, flag=flag):
                    self.plan = safe_plan()
                    self.plan["resource_changes"][0]["change"][side]["vpc_config"][0][flag] = False
                    self.assert_rejected()

    def test_rejects_any_other_cluster_attribute_change(self):
        for field, value in [
            ("version", "1.37"),
            ("tags", {"purpose": "different"}),
            ("role_arn", "arn:aws:iam::753833838884:role/another-role"),
        ]:
            with self.subTest(field=field):
                self.plan = safe_plan()
                self.plan["resource_changes"][0]["change"]["after"][field] = value
                self.assert_rejected()

    def test_rejects_subnet_and_security_group_changes(self):
        for field, value in [
            ("subnet_ids", ["subnet-different"]),
            ("security_group_ids", ["sg-different"]),
        ]:
            with self.subTest(field=field):
                self.plan = safe_plan()
                self.plan["resource_changes"][0]["change"]["after"]["vpc_config"][0][field] = value
                self.assert_rejected()

    def test_rejects_unexpected_or_wider_cidrs(self):
        for cidrs in [[OLD_CIDR], [NEW_CIDR, OTHER_CIDR], ["0.0.0.0/0"], ["::/0"]]:
            with self.subTest(cidrs=cidrs):
                self.change["after"]["vpc_config"][0]["public_access_cidrs"] = cidrs
                self.assert_rejected()

    def test_rejects_target_replacement_creation_or_deletion(self):
        for actions in [["delete", "create"], ["create", "delete"], ["create"], ["delete"]]:
            with self.subTest(actions=actions):
                self.change["actions"] = actions
                self.assert_rejected()

    def test_rejects_replacement_paths_import_move_and_deposed_objects(self):
        for location, key, value in [
            ("change", "replace_paths", [["name"]]),
            ("change", "importing", {"id": CLUSTER_NAME}),
            ("resource", "previous_address", "module.old.aws_eks_cluster.this"),
            ("resource", "deposed", "deadbeef"),
        ]:
            with self.subTest(key=key):
                self.plan = safe_plan()
                resource = self.plan["resource_changes"][0]
                target = resource["change"] if location == "change" else resource
                target[key] = value
                self.assert_rejected()

    def test_rejects_action_invocations(self):
        self.plan["action_invocations"] = [{"address": "action.aws_lambda_invoke.dangerous"}]
        self.assert_rejected()

    def test_rejects_state_only_imports_and_moves_on_noop_dependencies(self):
        for metadata in [
            {"previous_address": "module.old.aws_vpc.this"},
            {"deposed": "deadbeef"},
            {"importing": {"id": "vpc-cluster"}},
        ]:
            with self.subTest(metadata=metadata):
                self.plan = safe_plan()
                dependency = {
                    "address": "module.network.aws_vpc.this",
                    "mode": "managed",
                    "type": "aws_vpc",
                    "provider_name": "registry.terraform.io/hashicorp/aws",
                    "change": {"actions": ["no-op"], "before": {"id": "vpc-cluster"},
                               "after": {"id": "vpc-cluster"}, "after_unknown": {}},
                }
                if "importing" in metadata:
                    dependency["change"].update(metadata)
                else:
                    dependency.update(metadata)
                self.plan["resource_changes"].append(dependency)
                self.assert_rejected()

    def test_rejects_failed_or_deferred_plan(self):
        for key, value in [("errored", True), ("deferred_changes", [{"reason": "instance_count_unknown"}])]:
            with self.subTest(key=key):
                self.plan = safe_plan()
                self.plan[key] = value
                self.assert_rejected()

    def test_rejects_unsupported_major_format_version(self):
        self.plan["format_version"] = "2.0"
        self.assert_rejected()

    def test_rejects_malformed_vpc_config(self):
        for config in [None, [], [{}, {}]]:
            with self.subTest(config=config):
                self.plan = safe_plan()
                self.plan["resource_changes"][0]["change"]["after"]["vpc_config"] = config
                self.assert_rejected()


class CidrSafetyTests(unittest.TestCase):
    def test_accepts_ipv4_host_cidrs(self):
        self.assertEqual(set(ACCESS.validate_cidrs([OLD_CIDR, OTHER_CIDR])),
                         {OLD_CIDR, OTHER_CIDR})

    def test_rejects_non_host_or_non_ipv4_cidrs(self):
        for values in [[], ["0.0.0.0/0"], ["102.88.111.0/24"], ["::1/128"],
                       ["102.88.111.163"], ["999.1.1.1/32"], [None], "1.1.1.1/32"]:
            with self.subTest(values=values):
                with self.assertRaises(ACCESS.AccessError):
                    ACCESS.validate_cidrs(values)

    def test_replaces_only_previous_managed_address(self):
        configured = [OTHER_CIDR, OLD_CIDR]
        original = list(configured)
        result = ACCESS.build_target_cidrs(configured, OLD_CIDR, NEW_CIDR)
        self.assertEqual(set(result), {OTHER_CIDR, NEW_CIDR})
        self.assertEqual(configured, original)

    def test_first_singleton_replacement_uses_explicit_previous_address(self):
        self.assertEqual(ACCESS.build_target_cidrs([OLD_CIDR], OLD_CIDR, NEW_CIDR),
                         [NEW_CIDR])

    def test_without_previous_address_preserves_existing_approved_addresses(self):
        result = ACCESS.build_target_cidrs([OTHER_CIDR], None, NEW_CIDR)
        self.assertEqual(set(result), {OTHER_CIDR, NEW_CIDR})

    def test_does_not_duplicate_current_address(self):
        result = ACCESS.build_target_cidrs([OTHER_CIDR, NEW_CIDR], OLD_CIDR, NEW_CIDR)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result), {OTHER_CIDR, NEW_CIDR})

    def test_same_address_has_no_allowlist_churn(self):
        result = ACCESS.build_target_cidrs([OTHER_CIDR, NEW_CIDR], NEW_CIDR, NEW_CIDR)
        self.assertEqual(set(result), {OTHER_CIDR, NEW_CIDR})

    def test_build_rejects_wider_current_address(self):
        with self.assertRaises(ACCESS.AccessError):
            ACCESS.build_target_cidrs([OLD_CIDR], OLD_CIDR, "0.0.0.0/0")


class ManagedCidrRecoveryTests(unittest.TestCase):
    def test_failed_apply_replaces_pending_address_and_preserves_peer(self):
        next_cidr = "8.8.8.8/32"
        configured = [OTHER_CIDR, NEW_CIDR]
        marker = {"cluster_arn": ARN, "cidr": OLD_CIDR, "pending_cidr": NEW_CIDR}
        original_configured, original_marker = list(configured), dict(marker)
        previous = ACCESS.previous_managed_cidr(configured, marker, ARN)
        self.assertEqual(previous, NEW_CIDR)
        self.assertEqual(set(ACCESS.build_target_cidrs(configured, previous, next_cidr)),
                         {OTHER_CIDR, next_cidr})
        self.assertEqual(configured, original_configured)
        self.assertEqual(marker, original_marker)

    def test_rolled_back_planning_uses_completed_address_when_pending_is_absent(self):
        configured = [OTHER_CIDR, OLD_CIDR]
        marker = {"cluster_arn": ARN, "cidr": OLD_CIDR, "pending_cidr": NEW_CIDR}
        previous = ACCESS.previous_managed_cidr(configured, marker, ARN)
        self.assertEqual(previous, OLD_CIDR)
        self.assertEqual(set(ACCESS.build_target_cidrs(configured, previous, NEW_CIDR)),
                         {OTHER_CIDR, NEW_CIDR})

    def test_foreign_cluster_marker_cannot_remove_configured_peers(self):
        configured = [OTHER_CIDR, OLD_CIDR]
        marker = {"cluster_arn": ARN.replace("753833838884", "123456789012"),
                  "cidr": OLD_CIDR, "pending_cidr": OTHER_CIDR}
        previous = ACCESS.previous_managed_cidr(configured, marker, ARN)
        self.assertIsNone(previous)
        self.assertEqual(set(ACCESS.build_target_cidrs(configured, previous, NEW_CIDR)),
                         {OTHER_CIDR, OLD_CIDR, NEW_CIDR})

    def test_singleton_fallback_recovers_without_a_matching_marker(self):
        for marker in [{}, {"cluster_arn": ARN, "cidr": OTHER_CIDR},
                       {"cluster_arn": "foreign-cluster", "pending_cidr": OLD_CIDR}]:
            with self.subTest(marker=marker):
                previous = ACCESS.previous_managed_cidr([OLD_CIDR], marker, ARN)
                self.assertEqual(previous, OLD_CIDR)
                self.assertEqual(ACCESS.build_target_cidrs([OLD_CIDR], previous, NEW_CIDR),
                                 [NEW_CIDR])


class ClientPreflightTests(unittest.TestCase):
    def project_config(self):
        return {"clusters": [{"name": ARN, "cluster": {
            "server": "https://project.eu-north-1.eks.amazonaws.com",
        }}]}

    def test_offline_commands_do_not_read_kubeconfig(self):
        cases = [
            ("kubectl", []),
            ("kubectl", ["config", "current-context"]),
            ("kubectl", ["config", "view"]),
            ("kubectl", ["help", "get"]),
            ("kubectl", ["get", "pods", "--help"]),
            ("kubectl", ["version", "--client"]),
            ("kubectl", ["version", "--client=true"]),
            ("kubectl", ["completion", "zsh"]),
            ("helm", ["help", "template"]),
            ("helm", ["version"]),
            ("helm", ["repo", "list"]),
            ("helm", ["template", "example", "./chart"]),
            ("helm", ["template", "example", "./chart", "--validate=false"]),
            ("helm", ["template", "example", "./chart", "--dry-run=client"]),
        ]
        for client, args in cases:
            with self.subTest(client=client, args=args):
                with patch.object(ACCESS, "read_config") as read_config:
                    self.assertIs(ACCESS.preflight_target(client, args), False)
                    read_config.assert_not_called()

    def test_commands_for_project_cluster_need_preflight(self):
        for client, args in [
            ("kubectl", ["get", "nodes"]),
            ("kubectl", ["cluster-info"]),
            ("kubectl", ["version"]),
            ("helm", ["list", "--all-namespaces"]),
        ]:
            with self.subTest(client=client, args=args):
                with patch.object(ACCESS, "read_config", return_value=self.project_config()) as read_config:
                    self.assertIs(ACCESS.preflight_target(client, args), True)
                    read_config.assert_called_once_with([])

    def test_other_cluster_or_context_does_not_refresh_project(self):
        configurations = [
            {"clusters": [{"name": "local-kind", "cluster": {"server": "https://127.0.0.1:6443"}}]},
            {"clusters": [{"name": ARN.replace(CLUSTER_NAME, "another-cluster")}]},
            {"clusters": [{"name": ARN.replace("eu-north-1", "us-east-1")}]},
            {"clusters": [{"name": ARN.replace("753833838884", "123456789012")}]},
            {"clusters": []},
        ]
        for config in configurations:
            with self.subTest(config=config):
                with patch.object(ACCESS, "read_config", return_value=config) as read_config:
                    self.assertIs(ACCESS.preflight_target("kubectl", ["--context", "other", "get", "nodes"]), False)
                    read_config.assert_called_once_with(["--context", "other"])

    def test_explicit_context_config_cluster_and_user_are_preserved(self):
        cases = [
            ("kubectl", ["--context", "project", "--kubeconfig", "/tmp/project-kubeconfig", "get", "nodes"],
             ["--context", "project", "--kubeconfig", "/tmp/project-kubeconfig"]),
            ("kubectl", ["get", "pods", "--context=project", "--kubeconfig=/tmp/project-kubeconfig"],
             ["--context", "project", "--kubeconfig", "/tmp/project-kubeconfig"]),
            ("kubectl", ["get", "pods", "--cluster", ARN, "--user", "project-admin"],
             ["--cluster", ARN, "--user", "project-admin"]),
            ("helm", ["list", "--kube-context", "project", "--kubeconfig", "/tmp/project-kubeconfig"],
             ["--context", "project", "--kubeconfig", "/tmp/project-kubeconfig"]),
            ("helm", ["list", "--kube-context=project", "--kubeconfig=/tmp/project-kubeconfig"],
             ["--context", "project", "--kubeconfig", "/tmp/project-kubeconfig"]),
        ]
        for client, args, expected_flags in cases:
            with self.subTest(client=client, args=args):
                with patch.object(ACCESS, "read_config", return_value=self.project_config()) as read_config:
                    self.assertIs(ACCESS.preflight_target(client, args), True)
                    read_config.assert_called_once_with(expected_flags)

    def test_explicit_server_override_does_not_refresh_project(self):
        for client, args in [
            ("kubectl", ["get", "nodes", "--server", "https://other.example"]),
            ("kubectl", ["get", "nodes", "--server=https://other.example"]),
            ("kubectl", ["get", "nodes", "-s", "https://other.example"]),
            ("kubectl", ["get", "nodes", "-s=https://other.example"]),
            ("helm", ["list", "--kube-apiserver", "https://other.example"]),
        ]:
            with self.subTest(client=client, args=args):
                with patch.object(ACCESS, "read_config") as read_config:
                    self.assertIs(ACCESS.preflight_target(client, args), False)
                    read_config.assert_not_called()

    def test_exec_container_arguments_cannot_change_preflight_target(self):
        cases = [
            (["exec", "pod/example", "--", "echo", "--help"], []),
            (["exec", "pod/example", "--", "command", "--server=https://other.example"], []),
            (["exec", "pod/example", "--", "command", "-s", "https://other.example"], []),
            (["exec", "pod/example", "--", "command", "--context", "other"], []),
            (["exec", "pod/example", "--", "command", "--kubeconfig=/tmp/other-kubeconfig"], []),
            (["exec", "--context", "project", "pod/example", "--", "command", "--context", "other"],
             ["--context", "project"]),
        ]
        for args, expected_flags in cases:
            with self.subTest(args=args):
                with patch.object(ACCESS, "read_config", return_value=self.project_config()) as read_config:
                    self.assertIs(ACCESS.preflight_target("kubectl", args), True)
                    read_config.assert_called_once_with(expected_flags)

    def test_helm_template_validation_and_server_dry_run_need_preflight(self):
        for flags in [["--validate"], ["--validate=true"], ["--dry-run=server"], ["--dry-run", "server"]]:
            with self.subTest(flags=flags):
                with patch.object(ACCESS, "read_config", return_value=self.project_config()) as read_config:
                    self.assertIs(ACCESS.preflight_target("helm", ["template", "example", "./chart", *flags]), True)
                    read_config.assert_called_once_with([])


if __name__ == "__main__":
    unittest.main()
