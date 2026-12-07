output "vpc_id" {
  description = "ID of the VPC."
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  description = "CIDR assigned to the VPC."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_ids" {
  description = "Public ALB subnet IDs ordered by Availability Zone."

  value = [
    for availability_zone in sort(keys(aws_subnet.public)) :
    aws_subnet.public[availability_zone].id
  ]
}

output "private_eks_subnet_ids" {
  description = "Private EKS subnet IDs ordered by Availability Zone."

  value = [
    for availability_zone in sort(keys(aws_subnet.private_eks)) :
    aws_subnet.private_eks[availability_zone].id
  ]
}

output "private_rds_subnet_ids" {
  description = "Isolated private RDS subnet IDs ordered by Availability Zone."

  value = [
    for availability_zone in sort(keys(aws_subnet.private_rds)) :
    aws_subnet.private_rds[availability_zone].id
  ]
}

output "public_subnets_by_az" {
  description = "Map of public subnet IDs by Availability Zone."

  value = {
    for availability_zone, subnet in aws_subnet.public :
    availability_zone => subnet.id
  }
}

output "private_eks_subnets_by_az" {
  description = "Map of private EKS subnet IDs by Availability Zone."

  value = {
    for availability_zone, subnet in aws_subnet.private_eks :
    availability_zone => subnet.id
  }
}

output "private_rds_subnets_by_az" {
  description = "Map of private RDS subnet IDs by Availability Zone."

  value = {
    for availability_zone, subnet in aws_subnet.private_rds :
    availability_zone => subnet.id
  }
}

output "internet_gateway_id" {
  description = "ID of the Internet Gateway."
  value       = aws_internet_gateway.this.id
}

output "nat_gateway_id" {
  description = "ID of the temporary development NAT Gateway."
  value       = aws_nat_gateway.this.id
}

output "nat_eip_allocation_id" {
  description = "Allocation ID of the NAT Gateway Elastic IP."
  value       = aws_eip.nat.id
}

output "public_route_table_id" {
  description = "ID of the public route table."
  value       = aws_route_table.public.id
}

output "private_eks_route_table_id" {
  description = "ID of the private EKS route table."
  value       = aws_route_table.private_eks.id
}

output "private_rds_route_table_id" {
  description = "ID of the isolated RDS route table."
  value       = aws_route_table.private_rds.id
}
