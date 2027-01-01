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

variable "enable_aurora" {
  description = "Create Aurora from the snapshot in main.tf. Take a new manual snapshot before turning this off: no final snapshot is made."
  type        = bool
  default     = false
}

variable "enable_dms" {
  description = "Create the DMS instance, endpoints and task. Billed while it exists."
  type        = bool
  default     = false

  validation {
    condition     = !var.enable_dms || var.enable_aurora
    error_message = "DMS reads from Aurora, so enable_dms also needs enable_aurora = true."
  }
}

variable "enable_kafka" {
  description = "Create the Kafka EC2 host. Turning this off deletes the host and its topics."
  type        = bool
  default     = true
}
