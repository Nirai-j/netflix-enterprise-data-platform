
resource "aws_rds_cluster" "aurora" {
  cluster_identifier = "${var.project_name}-${var.environment}-aurora"

  engine         = "aurora-postgresql"
  engine_version = "14.24"

  # Restore the existing database from its snapshot
  snapshot_identifier = var.snapshot_identifier

  # Preserve logical replication configuration for DMS
  db_cluster_parameter_group_name = var.db_cluster_parameter_group_name

  backup_retention_period = 1

  db_subnet_group_name   = var.db_subnet_group_name
  vpc_security_group_ids = [var.security_group_id]

  skip_final_snapshot = true
  storage_encrypted   = true
}

resource "aws_rds_cluster_instance" "aurora" {
  identifier = "${var.project_name}-${var.environment}-aurora-instance"

  cluster_identifier = aws_rds_cluster.aurora.id

  instance_class = "db.t4g.medium"
  engine         = aws_rds_cluster.aurora.engine
}
