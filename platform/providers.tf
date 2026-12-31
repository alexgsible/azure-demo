terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    azapi   = { source = "Azure/azapi", version = "~> 2.0" }
    time    = { source = "hashicorp/time", version = "~> 0.12" }
  }

  # Settings are supplied at `terraform init` with -backend-config.
  backend "azurerm" {}
}

provider "azurerm" {
  # Subscription comes from the ARM_SUBSCRIPTION_ID environment variable.
  storage_use_azuread             = true
  resource_provider_registrations = "none"
  features {}
}
