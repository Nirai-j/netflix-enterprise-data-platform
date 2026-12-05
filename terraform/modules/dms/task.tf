resource "aws_dms_replication_task" "full_load_cdc" {

  replication_task_id = "${var.environment}-full-load-cdc"

  migration_type = "full-load-and-cdc"

  replication_instance_arn = aws_dms_replication_instance.this.replication_instance_arn

  source_endpoint_arn = aws_dms_endpoint.aurora_source.endpoint_arn

  target_endpoint_arn = aws_dms_endpoint.landing_target.endpoint_arn

  table_mappings = file("${path.module}/table-mappings.json")

  replication_task_settings = file("${path.module}/task-settings.json")
}