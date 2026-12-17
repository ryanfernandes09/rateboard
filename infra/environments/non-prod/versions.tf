terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "azurerm" {
  features {}

  # Register only the providers this stack uses. Azurerm 5 registers nothing
  # unless this list is set, and a first apply fails without them.
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.ContainerService",
    "Microsoft.ContainerRegistry",
    "Microsoft.Network",
    "Microsoft.ManagedIdentity",
    "Microsoft.KubernetesConfiguration",
    "Microsoft.Logic",
  ]
}
