resource "azurerm_user_assigned_identity" "control_plane" {
  name                = "id-${var.name}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

# Custom VNet clusters fail on the first apply without this grant, and Azure
# role assignments take a moment to propagate.
resource "azurerm_role_assignment" "network" {
  scope                = var.resource_group_id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.control_plane.principal_id
}

resource "time_sleep" "role_propagation" {
  depends_on      = [azurerm_role_assignment.network]
  create_duration = "60s"
}

resource "azurerm_kubernetes_cluster" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  dns_prefix          = var.dns_prefix
  sku_tier            = "Free"
  kubernetes_version  = var.kubernetes_version

  # Manual mode with no extra pools. Auto would create more nodes.
  node_provisioning_profile {
    mode                = "Manual"
    default_node_pools = "None"
  }

  default_node_pool {
    name                         = "system"
    temporary_name_for_rotation  = "sysrot"
    node_count                   = var.node_count
    vm_size                      = var.vm_size
    vnet_subnet_id               = var.subnet_id
    os_disk_size_gb              = 64
    os_disk_type                 = "Managed"
    os_sku                       = "Ubuntu"
    type                         = "VirtualMachineScaleSets"
    only_critical_addons_enabled = false

    upgrade_settings {
      max_surge = "1"
    }
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.control_plane.id]
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    pod_cidr            = "10.244.0.0/16"
    service_cidr        = "10.245.0.0/24"
    dns_service_ip      = "10.245.0.10"
    load_balancer_sku   = "standard"
    outbound_type       = "loadBalancer"
  }

  # No Log Analytics, Defender, or paid policy add-on. Those dominate a small bill.
  oidc_issuer_enabled       = true
  workload_identity_enabled = false
  azure_policy_enabled      = false
  local_account_disabled    = false
  private_cluster_enabled   = false

  tags = var.tags

  depends_on = [time_sleep.role_propagation]
}
