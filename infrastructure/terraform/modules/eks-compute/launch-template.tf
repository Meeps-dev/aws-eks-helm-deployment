resource "aws_launch_template" "nodes" {
  name_prefix = "${var.name_prefix}-node-"

  description = "Launch template for private EKS managed nodes."

  update_default_version = true

  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      delete_on_termination = true
      encrypted             = true

      volume_type = "gp3"
      volume_size = var.node_root_volume_size

      iops       = 3000
      throughput = 125
    }
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    http_protocol_ipv6          = "disabled"
    instance_metadata_tags      = "disabled"
  }

  tag_specifications {
    resource_type = "instance"

    tags = merge(
      var.resource_tags,
      {
        Name    = "${var.name_prefix}-node"
        purpose = "eks-managed-node"
      },
    )
  }

  tag_specifications {
    resource_type = "volume"

    tags = merge(
      var.resource_tags,
      {
        Name    = "${var.name_prefix}-node-volume"
        purpose = "eks-node-storage"
      },
    )
  }

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-node-launch-template"
      purpose = "eks-managed-node"
    },
  )
}
