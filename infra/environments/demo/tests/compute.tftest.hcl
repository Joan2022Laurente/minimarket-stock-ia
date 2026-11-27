mock_provider "aws" {
  mock_data "aws_ami" {
    override_during = plan
    defaults        = { id = "ami-00000000000000001" }
  }
}

run "private_demo_instance" {
  command = plan

  module {
    source = "../../modules/compute"
  }

  variables {
    ami_id                = "ami-00000000000000001"
    subnet_id             = "subnet-00000000000000001"
    security_group_id     = "sg-00000000000000001"
    instance_profile_name = "buenvecino-ec2-profile"
    tags                  = { Project = "BuenVecino" }
  }

  assert {
    condition = (
      aws_instance.demo.ami == var.ami_id && aws_instance.demo.instance_type == "t3.small" &&
      aws_instance.demo.subnet_id == var.subnet_id &&
      aws_instance.demo.vpc_security_group_ids == toset([var.security_group_id]) &&
      aws_instance.demo.associate_public_ip_address &&
      aws_instance.demo.iam_instance_profile == var.instance_profile_name
    )
    error_message = "La instancia debe reutilizar la identidad y el perímetro de Demo."
  }

  assert {
    condition = (
      one(aws_instance.demo.metadata_options).http_endpoint == "enabled" &&
      one(aws_instance.demo.metadata_options).http_tokens == "required" &&
      one(aws_instance.demo.metadata_options).http_put_response_hop_limit == 2 &&
      one(aws_instance.demo.credit_specification).cpu_credits == "standard"
    )
    error_message = "Se requieren IMDSv2, el Hop Limit previsto para Docker y créditos Standard."
  }

  assert {
    condition = (
      one(aws_instance.demo.root_block_device).encrypted &&
      one(aws_instance.demo.root_block_device).volume_type == "gp3" &&
      one(aws_instance.demo.root_block_device).volume_size == 30 &&
      aws_instance.demo.tags.Name == "buenvecino-ec2" &&
      aws_instance.demo.tags.Project == "BuenVecino"
    )
    error_message = "La instancia debe tener un volumen raíz gp3 cifrado y las etiquetas del proyecto."
  }
}
