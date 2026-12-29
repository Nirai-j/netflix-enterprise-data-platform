variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_id" {
  description = "Subnet with a route to the internet, needed to pull images."
  type        = string
}

variable "bucket_name" {
  type = string
}

variable "bucket_arn" {
  type = string
}

variable "instance_type" {
  description = "Must be an ARM (Graviton) type. Use t4g.medium if 2 GB is too tight."
  type        = string
  default     = "t4g.small"
}

variable "kafka_image" {
  type    = string
  default = "apache/kafka:4.4.0"
}

variable "s3_connector_url" {
  type    = string
  default = "https://github.com/Aiven-Open/cloud-storage-connectors-for-apache-kafka/releases/download/v3.4.6/s3-sink-connector-for-apache-kafka-3.4.6.tar"
}

variable "s3_connector_sha256" {
  type    = string
  default = "8264faba52cbac9f7703112448daf705cf8217ebc5b5a1d1a5d0603de129f828"
}
