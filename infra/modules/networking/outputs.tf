output "vnet_id" {
  description = "ID of the Rateboard virtual network."
  value       = azurerm_virtual_network.this.id
}

output "subnet_id" {
  description = "ID of the AKS node subnet."
  value       = azurerm_subnet.aks.id
}
