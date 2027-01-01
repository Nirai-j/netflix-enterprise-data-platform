# Single-node Kafka plus the S3 sink, for development.
# No inbound ports are open. Reach the host and the broker through SSM.

locals {
  name          = "${var.project_name}-${var.environment}-kafka"
  events_prefix = "events"
}

resource "aws_security_group" "kafka" {
  name        = "${local.name}-sg"
  description = "Kafka host: outbound only"
  vpc_id      = var.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role" "kafka" {
  name = "${local.name}-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.kafka.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# The sink can add event files and nothing else: no reads, no deletes.
resource "aws_iam_role_policy" "write_events" {
  name = "write-events"
  role = aws_iam_role.kafka.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:PutObject", "s3:AbortMultipartUpload"]
      Resource = "${var.bucket_arn}/${local.events_prefix}/*"
    }]
  })
}

resource "aws_iam_instance_profile" "kafka" {
  name = "${local.name}-profile"
  role = aws_iam_role.kafka.name
}

data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_instance" "kafka" {
  ami                         = data.aws_ssm_parameter.al2023_arm64.value
  instance_type               = var.instance_type
  subnet_id                   = var.public_subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.kafka.id]
  iam_instance_profile        = aws_iam_instance_profile.kafka.name
  user_data_replace_on_change = true

  user_data = templatefile("${path.module}/files/user_data.sh.tftpl", {
    kafka_image      = var.kafka_image
    connector_url    = var.s3_connector_url
    connector_sha256 = var.s3_connector_sha256
    worker_config    = file("${path.module}/files/connect-worker.properties")
    sink_config = templatefile("${path.module}/files/s3-sink.properties.tftpl", {
      bucket_name   = var.bucket_name
      aws_region    = var.aws_region
      events_prefix = local.events_prefix
    })
  })

  # Two hops so that the Connect container can use the instance role.
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = local.name }

  # Neither a newer Amazon Linux image nor stopping the host may rebuild the
  # broker. A stopped host has no public IP, which Terraform reads as a change.
  lifecycle {
    ignore_changes = [ami, associate_public_ip_address]
  }

  depends_on = [
    aws_iam_role_policy.write_events,
    aws_iam_role_policy_attachment.ssm,
  ]
}
