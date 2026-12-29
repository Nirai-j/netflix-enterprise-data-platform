variable "aws_region" {
  type = string
}

variable "environment" {
  type = string
}

variable "project_name" {
  type = string
}

variable "db_username" {}
variable "db_password" {
  sensitive = true
}

variable "enable_dms" {
  description = "Create the DMS instance, endpoints and task. Billed while it exists."
  type        = bool
  default     = false
}

variable "enable_kafka" {
  description = "Create the Kafka EC2 host. Turning this off deletes the host and its topics."
  type        = bool
  default     = true
}
