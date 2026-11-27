terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

locals {
  s3_access = {
    objects = {
      actions   = ["s3:GetObject", "s3:PutObject"]
      resources = ["${var.bucket_arns.objects}/productos/*", "${var.bucket_arns.objects}/comprobantes/*"]
    }
    backups = {
      actions   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
      resources = ["${var.bucket_arns.backups}/backups/daily/*", "${var.bucket_arns.backups}/backups/weekly/*"]
    }
  }
}

resource "aws_iam_role" "ec2" {
  name = "buenvecino-ec2-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
  tags = var.tags
}

resource "aws_iam_instance_profile" "ec2" {
  name = "buenvecino-ec2-profile"
  role = aws_iam_role.ec2.name
  tags = var.tags
}

resource "aws_iam_policy" "s3" {
  for_each = local.s3_access

  name        = "buenvecino-ec2-${each.key}"
  description = "Acceso runtime a los prefijos S3 de ${each.key} de Buen Vecino Demo"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = each.value.actions
      Resource = each.value.resources
    }]
  })
  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "s3" {
  for_each = aws_iam_policy.s3

  role       = aws_iam_role.ec2.name
  policy_arn = each.value.arn
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
