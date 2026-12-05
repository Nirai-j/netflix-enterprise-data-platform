resource "aws_dms_replication_subnet_group" "this" {

  replication_subnet_group_id = "${var.environment}-dms-subnet-group"

  replication_subnet_group_description = "DMS subnet group"

  subnet_ids = var.private_subnet_ids
}

resource "aws_dms_replication_instance" "this" {

  replication_instance_id = "${var.environment}-dms"

  replication_instance_class = "dms.t3.small"

  allocated_storage = 50

  publicly_accessible = false

  replication_subnet_group_id = aws_dms_replication_subnet_group.this.id

  vpc_security_group_ids = [var.dms_security_group_id]
}
