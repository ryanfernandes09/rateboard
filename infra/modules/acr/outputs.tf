output "id" {
  description = "Resource ID of the registry."
  value       = azurerm_container_registry.this.id
}

output "name" {
  description = "Registry name, used by az acr login."
  value       = azurerm_container_registry.this.name
}

output "login_server" {
  description = "Registry host used in image references."
  value       = azurerm_container_registry.this.login_server
}
