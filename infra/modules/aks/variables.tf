variable "name" {
  description = "AKS cluster name."
  type        = string
}

variable "dns_prefix" {
  description = "DNS prefix for the cluster API server. Must be unique in the region."
  type        = string
}

variable "location" {
  description = "Azure region for the cluster."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group that holds the cluster."
  type        = string
}

variable "resource_group_id" {
  description = "Resource group ID. The cluster identity is granted Network Contributor here."
  type        = string
}

variable "subnet_id" {
  description = "Subnet ID for the node pool."
  type        = string
}

variable "node_count" {
  description = "Fixed number of nodes. Autoscaling is off so the bill stays predictable."
  type        = number
  default     = 2

  validation {
    condition     = var.node_count >= 1 && var.node_count <= 3
    error_message = "Keep this starter between 1 and 3 nodes."
  }
}

variable "vm_size" {
  description = "Node size. Standard_B2s is the small default. Use Standard_B2as_v2 if the region rejects it."
  type        = string
  default     = "Standard_B2s"
}

variable "kubernetes_version" {
  description = "Optional AKS Kubernetes version. Null uses the current AKS default and does not auto-upgrade."
  type        = string
  default     = null
}

variable "tags" {
  description = "Tags applied to the cluster and its identity."
  type        = map(string)
  default     = {}
}

variable "power_schedule_enabled" {
  description = "Stop the cluster at 10pm Eastern and start it at 6am Eastern. Stopping deallocates the node-pool VMs."
  type        = bool
  default     = false
}
