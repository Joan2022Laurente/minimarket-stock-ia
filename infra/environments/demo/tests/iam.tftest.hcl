mock_provider "aws" {}

variables {
  bucket_arns = {
    objects = "arn:aws:s3:::buenvecino-objects-demo-fixture0001"
    backups = "arn:aws:s3:::buenvecino-backups-demo-fixture0001"
  }
  tags = {
    Project   = "BuenVecino", Environment = "Demo", Course = "ServiciosCloud",
    ManagedBy = "CloudTeam", Institution = "UTP", Year = "2026"
  }
}

run "ec2_runtime_permissions" {
  command = plan

  module {
    source = "../../modules/iam"
  }

  override_resource {
    target          = aws_iam_policy.s3["objects"]
    override_during = plan
    values          = { arn = "arn:aws:iam::000000000000:policy/buenvecino-ec2-objects" }
  }

  override_resource {
    target          = aws_iam_policy.s3["backups"]
    override_during = plan
    values          = { arn = "arn:aws:iam::000000000000:policy/buenvecino-ec2-backups" }
  }

  assert {
    condition = jsondecode(aws_iam_role.ec2.assume_role_policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" }
      }]
    }))
    error_message = "La confianza IAM debe permitir exclusivamente el servicio EC2."
  }

  assert {
    condition = (
      output.ec2_role_name == "buenvecino-ec2-role" &&
      output.ec2_instance_profile_name == "buenvecino-ec2-profile" &&
      aws_iam_instance_profile.ec2.role == aws_iam_role.ec2.name &&
      tomap(aws_iam_role.ec2.tags) == var.tags &&
      tomap(aws_iam_instance_profile.ec2.tags) == var.tags
    )
    error_message = "El perfil, el rol y sus etiquetas deben coincidir con el contrato."
  }

  assert {
    condition = (
      toset(keys(aws_iam_policy.s3)) == toset(["objects", "backups"]) &&
      alltrue([for key, policy in aws_iam_policy.s3 :
        aws_iam_role_policy_attachment.s3[key].policy_arn == policy.arn &&
        aws_iam_role_policy_attachment.s3[key].role == aws_iam_role.ec2.name &&
        tomap(policy.tags) == var.tags
      ]) &&
      aws_iam_role_policy_attachment.ssm.role == aws_iam_role.ec2.name &&
      aws_iam_role_policy_attachment.ssm.policy_arn == "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
    )
    error_message = "El rol debe recibir las dos políticas propias y solo la política administrada de SSM."
  }

  assert {
    condition = jsondecode(aws_iam_policy.s3["objects"].policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = ["${var.bucket_arns.objects}/productos/*", "${var.bucket_arns.objects}/comprobantes/*"]
      }]
    }))
    error_message = "Objects debe permitir solo lectura y escritura de objetos en los dos prefijos de la aplicación."
  }

  assert {
    condition = jsondecode(aws_iam_policy.s3["backups"].policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
        Resource = ["${var.bucket_arns.backups}/backups/daily/*", "${var.bucket_arns.backups}/backups/weekly/*"]
      }]
    }))
    error_message = "Backups debe permitir solo escritura, lectura y recuperación por versión en sus dos prefijos."
  }
}

run "reject_shared_bucket" {
  command = plan

  module {
    source = "../../modules/iam"
  }

  variables {
    bucket_arns = {
      objects = "arn:aws:s3:::buenvecino-objects-demo-fixture0001"
      backups = "arn:aws:s3:::buenvecino-objects-demo-fixture0001"
    }
  }

  expect_failures = [var.bucket_arns]
}
