resource "aws_dms_endpoint" "aurora_source" {

  endpoint_id   = "${var.environment}-aurora-source"
  endpoint_type = "source"

  engine_name = "postgres"

  server_name = var.aurora_endpoint
  port        = 5432

  database_name = var.database_name

  username = var.db_username
  password = var.db_password

  ssl_mode = "none"
}

resource "aws_dms_endpoint" "landing_target" {

  endpoint_id   = "${var.environment}-landing-target"
  endpoint_type = "target"

  engine_name = "s3"

  s3_settings {

    bucket_name = var.bucket_name

    bucket_folder = "landing"

    service_access_role_arn = var.dms_s3_role_arn


    compression_type = "NONE"

    csv_row_delimiter = "\n"

    csv_delimiter = ","

    timestamp_column_name = "DMS_LOAD_TIME"
  }
}