mock_provider "aws" {
  mock_data "aws_availability_zones" {
    override_during = plan
    defaults        = { names = ["us-east-2a"] }
  }
}

run "demo_storage_and_network" {
  command = plan

  variables {
    expected_account_id = "000000000000"
  }

  assert {
    condition = (
      output.objects_bucket_name == "buenvecino-objects-demo-${substr(sha256("buenvecino/demo/us-east-2/000000000000"), 0, 16)}" &&
      output.backups_bucket_name == "buenvecino-backups-demo-${substr(sha256("buenvecino/demo/us-east-2/000000000000"), 0, 16)}" &&
      output.ec2_instance_profile_name == "buenvecino-ec2-profile"
    )
    error_message = "El entorno Demo debe conectar los módulos y producir nombres estables."
  }

  assert {
    condition = (
      output.aws_region == "us-east-2" && output.availability_zone == "us-east-2a" &&
      output.vpc_cidr == "10.42.0.0/16" && output.public_subnet_cidr == "10.42.1.0/24" &&
      output.private_subnet_cidr == "10.42.2.0/24"
    )
    error_message = "El entorno integrado debe conservar el contrato de red de CLOUD-002."
  }
}

run "persistent_bucket_controls" {
  command = plan

  module {
    source = "../../modules/storage"
  }

  variables {
    bucket_suffix = "fixture0001"
    tags = {
      Project   = "BuenVecino", Environment = "Demo", Course = "ServiciosCloud",
      ManagedBy = "CloudTeam", Institution = "UTP", Year = "2026"
    }
  }

  override_resource {
    target          = aws_s3_bucket.data["objects"]
    override_during = plan
    values          = { id = "buenvecino-objects-demo-fixture0001", arn = "arn:aws:s3:::buenvecino-objects-demo-fixture0001" }
  }

  override_resource {
    target          = aws_s3_bucket.data["backups"]
    override_during = plan
    values          = { id = "buenvecino-backups-demo-fixture0001", arn = "arn:aws:s3:::buenvecino-backups-demo-fixture0001" }
  }

  assert {
    condition = toset(keys(aws_s3_bucket.data)) == toset(["objects", "backups"]) && alltrue([
      for key, bucket in aws_s3_bucket.data :
      bucket.bucket == "buenvecino-${key}-demo-fixture0001" && !bucket.force_destroy &&
      tomap(bucket.tags) == tomap(merge(var.tags, { Name = bucket.bucket }))
    ])
    error_message = "Los dos buckets deben ser distintos, etiquetados y sin borrado forzado."
  }

  assert {
    condition = alltrue([
      for key, bucket in aws_s3_bucket.data :
      aws_s3_bucket_public_access_block.data[key].bucket == bucket.id &&
      aws_s3_bucket_public_access_block.data[key].block_public_acls &&
      aws_s3_bucket_public_access_block.data[key].ignore_public_acls &&
      aws_s3_bucket_public_access_block.data[key].block_public_policy &&
      aws_s3_bucket_public_access_block.data[key].restrict_public_buckets &&
      one(aws_s3_bucket_ownership_controls.data[key].rule).object_ownership == "BucketOwnerEnforced" &&
      one(aws_s3_bucket_versioning.data[key].versioning_configuration).status == "Enabled" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.data[key].rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    ])
    error_message = "Se requieren los cuatro controles públicos, propietario del bucket, versionamiento y SSE-S3."
  }

  assert {
    condition = alltrue([
      for key, bucket in aws_s3_bucket.data :
      jsondecode(aws_s3_bucket_policy.deny_insecure_transport[key].policy) == jsondecode(jsonencode({
        Version = "2012-10-17"
        Statement = [{
          Sid       = "DenyInsecureTransport", Effect = "Deny", Principal = "*", Action = "s3:*"
          Resource  = [bucket.arn, "${bucket.arn}/*"]
          Condition = { Bool = { "aws:SecureTransport" = "false" } }
        }]
      }))
    ])
    error_message = "Cada política de bucket debe denegar transporte inseguro para el bucket y sus objetos."
  }

  assert {
    condition = alltrue([
      for config in aws_s3_bucket_lifecycle_configuration.data :
      length(config.rule) == 1 &&
      one(config.rule).status == "Enabled" &&
      one(one(config.rule).abort_incomplete_multipart_upload).days_after_initiation == 7 &&
      length(one(config.rule).expiration) == 0 && length(one(config.rule).noncurrent_version_expiration) == 0
    ])
    error_message = "Por defecto solo se deben abortar cargas incompletas a los siete días."
  }
}

run "optional_noncurrent_retention" {
  command = plan

  module {
    source = "../../modules/storage"
  }

  variables {
    bucket_suffix              = "fixture0001"
    tags                       = { Project = "BuenVecino" }
    noncurrent_expiration_days = 30
  }

  assert {
    condition = alltrue([
      for config in aws_s3_bucket_lifecycle_configuration.data :
      length(config.rule) == 2 &&
      alltrue([for rule in config.rule : length(rule.expiration) == 0]) &&
      one(flatten([for rule in config.rule : rule.noncurrent_version_expiration])).noncurrent_days == 30
    ])
    error_message = "La ventana optativa solo puede afectar versiones no vigentes."
  }
}
