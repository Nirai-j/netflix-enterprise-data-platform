output "environment" {

  value = var.environment
}

output "kafka_instance_id" {
  value = one(module.kafka[*].instance_id)
}
