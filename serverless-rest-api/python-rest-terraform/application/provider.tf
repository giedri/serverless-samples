# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

provider "aws" {
  default_tags {
    tags = {
      created-by : "terraform"
      project : var.serverless_application_name
      environment : var.environment
    }
  }
}

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.21.0" # first release that accepts the python3.14 Lambda runtime
    }
  }
  backend "s3" {}
}
