output "resource_group_name" {
  description = "Resource group that holds this environment."
  value       = azurerm_resource_group.this.name
}

output "cluster_name" {
  description = "AKS cluster name."
  value       = module.aks.cluster_name
}

output "acr_name" {
  description = "Container registry name. Store this as the ACR_NAME GitHub secret."
  value       = module.acr.name
}

output "acr_login_server" {
  description = "Container registry host. Store this as the ACR_LOGIN_SERVER GitHub secret."
  value       = module.acr.login_server
}

output "get_credentials" {
  description = "Command that writes a kubeconfig for this cluster."
  value       = "az aks get-credentials --resource-group ${azurerm_resource_group.this.name} --name ${module.aks.cluster_name}"
}
