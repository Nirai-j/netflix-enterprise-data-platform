
variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "db_subnet_group_name" {
  type = string
}

variable "security_group_id" {
  type = string
}

variable "snapshot_identifier" {
  type = string
}

variable "db_cluster_parameter_group_name" {
  type = string
}
