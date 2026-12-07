# ElastiCache Redis in private subnets, reachable only from EKS, with
# encryption in transit and at rest and an AUTH token. Single node is a
# demo cost trade-off; production would enable automatic failover with a
# replica in a second AZ.

resource "aws_elasticache_subnet_group" "this" {
  name       = "${var.name}-redis"
  subnet_ids = var.private_subnet_ids
}

resource "aws_security_group" "this" {
  name        = "${var.name}-redis"
  description = "Redis from EKS nodes only"
  vpc_id      = var.vpc_id

  ingress {
    description     = "Redis from EKS"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = var.allowed_security_group_ids
  }

  # No egress rules: security groups are stateful, replies to inbound
  # connections are allowed without an open egress rule.

  tags = { Name = "${var.name}-redis" }
}

resource "aws_elasticache_replication_group" "this" {
  #checkov:skip=CKV_AWS_191:At-rest encryption enabled with AWS-managed key; CMK is a documented option
  #checkov:skip=CKV2_AWS_50:Single-node cache is a documented demo cost trade-off; prod enables failover
  replication_group_id = "${var.name}-redis"
  description          = "Cache for the demo API"
  engine               = "redis"
  engine_version       = "7.1"
  node_type            = var.node_type
  num_cache_clusters   = 1
  port                 = 6379

  subnet_group_name  = aws_elasticache_subnet_group.this.name
  security_group_ids = [aws_security_group.this.id]

  transit_encryption_enabled = true
  at_rest_encryption_enabled = true
  auth_token                 = var.auth_token

  tags = { Name = "${var.name}-redis" }
}
