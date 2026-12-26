terraform {
  required_version = "= 1.17.2"

  required_providers {
    null = {
      source  = "hashicorp/null"
      version = "3.2.4"
    }
  }
}

resource "null_resource" "fixture" {}
