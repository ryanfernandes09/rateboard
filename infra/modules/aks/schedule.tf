# AKS replaces nodes that are deallocated underneath it, so the schedule stops
# and starts the cluster. That deallocates the node-pool VMs and brings the
# same pool back. The control plane on the Free tier is not billed either way.
# 10pm and 6am are Eastern local time, including daylight saving.

locals {
  aks_api_version = "2024-05-01"
  cluster_uri     = "https://management.azure.com${azurerm_kubernetes_cluster.this.id}"
  arm_auth = var.power_schedule_enabled ? {
    type     = "ManagedServiceIdentity"
    identity = azurerm_user_assigned_identity.power[0].client_id
    audience = "https://management.azure.com"
  } : null
}

resource "azurerm_user_assigned_identity" "power" {
  count = var.power_schedule_enabled ? 1 : 0

  name                = "id-${var.name}-power"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_role_definition" "power" {
  count = var.power_schedule_enabled ? 1 : 0

  name        = "aks-power-${var.name}"
  scope       = var.resource_group_id
  description = "Read an AKS cluster and start or stop it."

  permissions {
    actions = [
      "Microsoft.ContainerService/managedClusters/read",
      "Microsoft.ContainerService/managedClusters/start/action",
      "Microsoft.ContainerService/managedClusters/stop/action",
    ]
    not_actions = []
  }

  assignable_scopes = [var.resource_group_id]
}

resource "time_sleep" "power_role" {
  count = var.power_schedule_enabled ? 1 : 0

  depends_on      = [azurerm_role_definition.power]
  create_duration = "60s"
}

resource "azurerm_role_assignment" "power" {
  count = var.power_schedule_enabled ? 1 : 0

  scope              = azurerm_kubernetes_cluster.this.id
  role_definition_id = azurerm_role_definition.power[0].role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.power[0].principal_id

  depends_on = [time_sleep.power_role]
}

resource "azurerm_logic_app_workflow" "stop" {
  count = var.power_schedule_enabled ? 1 : 0

  name                = "logic-${var.name}-stop"
  location            = var.location
  resource_group_name = var.resource_group_name
  enabled             = true

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.power[0].id]
  }

  tags = var.tags
}

resource "azurerm_logic_app_workflow" "start" {
  count = var.power_schedule_enabled ? 1 : 0

  name                = "logic-${var.name}-start"
  location            = var.location
  resource_group_name = var.resource_group_name
  enabled             = true

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.power[0].id]
  }

  tags = var.tags
}

resource "azurerm_logic_app_trigger_recurrence" "stop" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "nightly"
  logic_app_id = azurerm_logic_app_workflow.stop[0].id
  frequency    = "Day"
  interval     = 1
  time_zone    = "Eastern Standard Time"

  schedule {
    at_these_hours   = [22]
    at_these_minutes = [0]
  }
}

resource "azurerm_logic_app_trigger_recurrence" "start" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "morning"
  logic_app_id = azurerm_logic_app_workflow.start[0].id
  frequency    = "Day"
  interval     = 1
  time_zone    = "Eastern Standard Time"

  schedule {
    at_these_hours   = [6]
    at_these_minutes = [0]
  }
}

resource "azurerm_logic_app_action_custom" "stop_read" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "ReadCluster"
  logic_app_id = azurerm_logic_app_workflow.stop[0].id

  body = jsonencode({
    type = "Http"
    inputs = {
      method         = "GET"
      uri            = "${local.cluster_uri}?api-version=${local.aks_api_version}"
      authentication = local.arm_auth
    }
    runAfter = {}
  })

  depends_on = [azurerm_logic_app_trigger_recurrence.stop]
}

resource "azurerm_logic_app_action_custom" "stop" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "StopIfRunning"
  logic_app_id = azurerm_logic_app_workflow.stop[0].id

  body = jsonencode({
    type = "If"
    expression = {
      and = [{
        equals = [
          "@body('ReadCluster')?['properties']?['powerState']?['code']",
          "Running",
        ]
      }]
    }
    actions = {
      StopCluster = {
        type = "Http"
        inputs = {
          method         = "POST"
          uri            = "${local.cluster_uri}/stop?api-version=${local.aks_api_version}"
          authentication = local.arm_auth
        }
      }
    }
    else = {
      actions = {}
    }
    runAfter = {
      ReadCluster = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.stop_read]
}

resource "azurerm_logic_app_action_custom" "start_read" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "ReadCluster"
  logic_app_id = azurerm_logic_app_workflow.start[0].id

  body = jsonencode({
    type = "Http"
    inputs = {
      method         = "GET"
      uri            = "${local.cluster_uri}?api-version=${local.aks_api_version}"
      authentication = local.arm_auth
    }
    runAfter = {}
  })

  depends_on = [azurerm_logic_app_trigger_recurrence.start]
}

resource "azurerm_logic_app_action_custom" "start" {
  count = var.power_schedule_enabled ? 1 : 0

  name         = "StartIfStopped"
  logic_app_id = azurerm_logic_app_workflow.start[0].id

  body = jsonencode({
    type = "If"
    expression = {
      and = [{
        equals = [
          "@body('ReadCluster')?['properties']?['powerState']?['code']",
          "Stopped",
        ]
      }]
    }
    actions = {
      StartCluster = {
        type = "Http"
        inputs = {
          method         = "POST"
          uri            = "${local.cluster_uri}/start?api-version=${local.aks_api_version}"
          authentication = local.arm_auth
        }
      }
    }
    else = {
      actions = {}
    }
    runAfter = {
      ReadCluster = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.start_read]
}
