#!/usr/bin/env python3
"""Compare the development EKS nodes with Terraform state and security requirements."""

import json
import os
import subprocess
import sys
from pathlib import Path


class ValidationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def run_json(*args):
    result = subprocess.run(
        args, check=True, capture_output=True, text=True, timeout=180
    )
    return json.loads(result.stdout)


def aws(*args):
    return run_json(
        "aws", *args, "--region", os.environ["AWS_REGION"],
        "--output", "json", "--no-cli-pager",
        "--cli-connect-timeout", "10", "--cli-read-timeout", "30",
    )


def state_resource(state, module, resource_type, name):
    matches = [
        instance["attributes"]
        for resource in state["resources"]
        if resource["mode"] == "managed"
        and resource.get("module") == module
        and resource["type"] == resource_type
        and resource["name"] == name
        for instance in resource["instances"]
        if not instance.get("deposed")
    ]
    require(len(matches) == 1, f"Expected one {module}.{resource_type}.{name} in state")
    return matches[0]


def check_tags(resource, expected_tags, label):
    actual = {tag["Key"]: tag["Value"] for tag in resource.get("Tags", [])}
    for key, expected in expected_tags.items():
        require(
            actual.get(key) == expected,
            f"{label}: tag {key!r}: expected {expected!r}, got {actual.get(key)!r}",
        )


def main():
    for name in ("TF_ROOT", "KUBECONFIG", "AWS_REGION"):
        require(os.environ.get(name), f"{name} is unset; source scripts/eks-env.sh first")
    require(Path(os.environ["KUBECONFIG"]).is_file(), "KUBECONFIG does not name an existing file")

    # A changed hotspot IP may need a Terraform update before bounded API reads.
    # This preflight has its own locking and graceful cancellation handling.
    subprocess.run([
        sys.executable, str(Path(__file__).with_name("eks-access.py")),
        "preflight", "--client", "kubectl", "--", "get", "nodes",
    ], check=True)

    # Read state once without printing its contents or requiring provider schemas.
    print("Reading the applied Terraform state...", flush=True)
    state = run_json("terraform", f"-chdir={os.environ['TF_ROOT']}", "state", "pull")
    network = state["outputs"]["network"]["value"]
    expected_tags = state["outputs"]["common_tags"]["value"]
    group = state_resource(state, "module.eks_compute", "aws_eks_node_group", "this")
    template = state_resource(state, "module.eks_compute", "aws_launch_template", "nodes")
    expected_types = set(group["instance_types"])
    require(expected_types, "Terraform state contains no expected node instance types")
    expected_count = group["scaling_config"][0]["desired_size"]
    require(expected_count == 2, f"This checkpoint requires two nodes; state records {expected_count}")
    expected_zones = {
        instance["attributes"]["availability_zone"]
        for resource in state["resources"]
        if resource["mode"] == "managed"
        and resource.get("module") == "module.network"
        and resource["type"] == "aws_subnet"
        and resource["name"] == "private_eks"
        for instance in resource["instances"]
    }
    require(len(expected_zones) == 2, f"Expected two EKS subnet zones in state, got {expected_zones}")

    print("Checking Kubernetes node registration and readiness...", flush=True)
    nodes = run_json("kubectl", "--request-timeout=30s", "get", "nodes", "-o", "json")["items"]
    require(len(nodes) == expected_count, f"Expected {expected_count} nodes, got {len(nodes)}")
    for node in nodes:
        ready = any(
            item["type"] == "Ready" and item["status"] == "True"
            for item in node["status"].get("conditions", [])
        )
        require(ready, f"Node {node['metadata']['name']} is not Ready")
    instance_ids = [node["spec"]["providerID"].rsplit("/", 1)[-1] for node in nodes]
    require(len(set(instance_ids)) == expected_count, "Node provider IDs are not unique")
    print("Inspecting the registered EC2 instances...", flush=True)
    response = aws("ec2", "describe-instances", "--instance-ids", *instance_ids)
    instances = [instance for reservation in response["Reservations"] for instance in reservation["Instances"]]
    require({item["InstanceId"] for item in instances} == set(instance_ids), "EC2 results do not match Kubernetes node IDs")

    print("Expected instance types from Terraform: " + ", ".join(sorted(expected_types)), flush=True)
    zones = set()
    for index, instance in enumerate(sorted(instances, key=lambda item: item["Placement"]["AvailabilityZone"]), 1):
        label = instance["InstanceId"]
        zone = instance["Placement"]["AvailabilityZone"]
        zones.add(zone)
        print(f"NODE {index} ({label})", flush=True)
        require(instance["State"]["Name"] == "running", f"{label}: instance is not running")
        require(instance["InstanceType"] in expected_types, f"{label}: expected type in {sorted(expected_types)}, got {instance['InstanceType']}")
        require(instance["VpcId"] == network["vpc_id"], f"{label}: unexpected VPC")
        require(instance["SubnetId"] in network["private_eks_subnet_ids"], f"{label}: not in a planned private EKS subnet")
        require(not instance.get("PublicIpAddress"), f"{label}: public IP is present")
        require(not any(eni.get("Association", {}).get("PublicIp") for eni in instance["NetworkInterfaces"]), f"{label}: network interface has a public IP")
        require(not instance.get("KeyName"), f"{label}: SSH key is present")

        metadata = instance["MetadataOptions"]
        require(metadata["State"] == "applied", f"{label}: metadata options are still pending")
        require(metadata["HttpEndpoint"] == "enabled", f"{label}: metadata endpoint is not enabled")
        require(metadata["HttpTokens"] == "required", f"{label}: IMDSv2 is not required")
        require(metadata["HttpPutResponseHopLimit"] == 1, f"{label}: expected metadata hop limit 1, got {metadata['HttpPutResponseHopLimit']}; apply the pending Terraform node update")

        roots = [mapping for mapping in instance["BlockDeviceMappings"] if mapping["DeviceName"] == instance["RootDeviceName"]]
        require(len(roots) == 1, f"{label}: expected one root block-device mapping")
        root = roots[0]
        require(root["Ebs"]["DeleteOnTermination"] is True, f"{label}: root delete-on-termination is disabled")
        planned_roots = [mapping for mapping in template["block_device_mappings"] if mapping["device_name"] == instance["RootDeviceName"]]
        require(len(planned_roots) == 1, f"{label}: no matching root mapping in Terraform")
        expected_size = int(planned_roots[0]["ebs"][0]["volume_size"])
        volume = aws("ec2", "describe-volumes", "--volume-ids", root["Ebs"]["VolumeId"])["Volumes"][0]
        require(volume["Encrypted"] is True, f"{label}: root volume is not encrypted")
        require(volume["VolumeType"] == "gp3", f"{label}: expected gp3, got {volume['VolumeType']}")
        require(volume["Size"] == expected_size, f"{label}: expected {expected_size} GiB, got {volume['Size']}")
        check_tags(instance, expected_tags, label)
        check_tags(volume, expected_tags, volume["VolumeId"])

        print(f"  Instance type: {instance['InstanceType']}")
        print(f"  Availability Zone: {zone}")
        print("  Private EKS subnet: verified")
        print("  Public IP: absent")
        print("  SSH key: absent")
        print("  IMDSv2: required")
        print("  Metadata hop limit: 1")
        print(f"  Root storage: encrypted {expected_size} GiB GP3")
        print("  Delete on termination: enabled")
        print("  Instance and volume tags: verified", flush=True)

    require(zones == expected_zones, f"Expected one node in each of {sorted(expected_zones)}, got {sorted(zones)}")
    require(template["metadata_options"][0]["http_put_response_hop_limit"] == 1, "Terraform state still records an outdated launch-template hop limit")
    print("\nNODE_SECURITY_VALIDATION_PASSED", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValidationError, KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"NODE_SECURITY_VALIDATION_FAILED: {exc}", file=sys.stderr, flush=True)
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr.strip(), file=sys.stderr)
        sys.exit(1)
