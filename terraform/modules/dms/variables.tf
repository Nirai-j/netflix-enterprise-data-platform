variable "environment" {
  type = string
}

variable "dms_security_group_id" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}



variable "aurora_endpoint" {}
variable "database_name" {}
variable "db_username" {}
variable "db_password" {}

variable "bucket_name" {}

variable "dms_s3_role_arn" {}