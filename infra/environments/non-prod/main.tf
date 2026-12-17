locals {
  tags = {
    project     = "rateboard"
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "azurerm_resource_group" "this" {
  name     = "rg-rateboard-${var.environment}"
  location = var.location
  tags     = local.tags
}

resource "random_string" "suffix" {
  length  = 4
  special = false
  upper   = false
}

module "networking" {
  source = "../../modules/networking"

  environment         = var.environment
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  address_space       = var.vnet_address_space
  subnet_prefix       = var.aks_subnet_prefix
  tags                = local.tags
}

module "acr" {
  source = "../../modules/acr"

  name                = "rateboard${var.environment}${random_string.suffix.result}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "aks" {
  source = "../../modules/aks"

  name                   = "aks-rateboard-${var.environment}"
  dns_prefix             = "rb-${var.environment}-${random_string.suffix.result}"
  location               = azurerm_resource_group.this.location
  resource_group_name    = azurerm_resource_group.this.name
  resource_group_id      = azurerm_resource_group.this.id
  subnet_id              = module.networking.subnet_id
  node_count             = var.node_count
  vm_size                = var.vm_size
  kubernetes_version     = var.kubernetes_version
  power_schedule_enabled = true
  tags                   = local.tags
}

resource "azurerm_role_assignment" "acr_pull" {
  scope                = module.acr.id
  role_definition_name = "AcrPull"
  principal_id         = module.aks.kubelet_object_id
}
