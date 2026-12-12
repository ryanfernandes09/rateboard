output "cluster_id" {
  description = "Resource ID of the AKS cluster."
  value       = azurerm_kubernetes_cluster.this.id
}

output "cluster_name" {
  description = "AKS cluster name."
  value       = azurerm_kubernetes_cluster.this.name
}

output "kubelet_object_id" {
  description = "Object ID of the kubelet identity. Grant this identity AcrPull."
  value       = azurerm_kubernetes_cluster.this.kubelet_identity[0].object_id
}

output "node_resource_group" {
  description = "Azure-managed resource group that holds the node VMs."
  value       = azurerm_kubernetes_cluster.this.node_resource_group
}
