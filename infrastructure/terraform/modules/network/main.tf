locals {
  public_subnets = {
    for index, availability_zone in var.availability_zones :
    availability_zone => {
      cidr_block = var.public_subnet_cidrs[index]
      number     = index + 1
    }
  }

  private_eks_subnets = {
    for index, availability_zone in var.availability_zones :
    availability_zone => {
      cidr_block = var.private_eks_subnet_cidrs[index]
      number     = index + 1
    }
  }

  private_rds_subnets = {
    for index, availability_zone in var.availability_zones :
    availability_zone => {
      cidr_block = var.private_rds_subnet_cidrs[index]
      number     = index + 1
    }
  }
}

resource "aws_vpc" "this" {
  cidr_block = var.vpc_cidr

  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.name_prefix}-vpc"
  }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${var.name_prefix}-igw"
  }
}

resource "aws_subnet" "public" {
  for_each = local.public_subnets

  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = each.value.cidr_block

  map_public_ip_on_launch = true

  tags = {
    Name                     = "${var.name_prefix}-public-${each.key}"
    "network-tier"           = "public"
    purpose                  = "load-balancer"
    "kubernetes.io/role/elb" = "1"
  }
}

resource "aws_subnet" "private_eks" {
  for_each = local.private_eks_subnets

  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = each.value.cidr_block

  map_public_ip_on_launch = false

  tags = {
    Name                              = "${var.name_prefix}-private-eks-${each.key}"
    "network-tier"                    = "private"
    purpose                           = "eks-nodes"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

resource "aws_subnet" "private_rds" {
  for_each = local.private_rds_subnets

  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = each.value.cidr_block

  map_public_ip_on_launch = false

  tags = {
    Name           = "${var.name_prefix}-private-rds-${each.key}"
    "network-tier" = "isolated"
    purpose        = "database"
  }
}

resource "aws_eip" "nat" {
  domain = "vpc"

  depends_on = [
    aws_internet_gateway.this,
  ]

  tags = {
    Name = "${var.name_prefix}-nat-eip"
  }
}

resource "aws_nat_gateway" "this" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[var.availability_zones[0]].id

  connectivity_type = "public"
  availability_mode = "zonal"

  depends_on = [
    aws_internet_gateway.this,
  ]

  tags = {
    Name = "${var.name_prefix}-nat"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name           = "${var.name_prefix}-public-rt"
    "network-tier" = "public"
  }
}

resource "aws_route" "public_default_ipv4" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private_eks" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name           = "${var.name_prefix}-private-eks-rt"
    "network-tier" = "private"
  }
}

resource "aws_route" "private_eks_default_ipv4" {
  route_table_id         = aws_route_table.private_eks.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.this.id
}

resource "aws_route_table_association" "private_eks" {
  for_each = aws_subnet.private_eks

  subnet_id      = each.value.id
  route_table_id = aws_route_table.private_eks.id
}

resource "aws_route_table" "private_rds" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name           = "${var.name_prefix}-private-rds-rt"
    "network-tier" = "isolated"
  }
}

resource "aws_route_table_association" "private_rds" {
  for_each = aws_subnet.private_rds

  subnet_id      = each.value.id
  route_table_id = aws_route_table.private_rds.id
}
