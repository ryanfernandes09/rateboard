variable "environment" {
  description = "Short environment name used in Azure resource names. Lowercase letters and numbers only."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z0-9]+$", var.environment))
    error_message = "environment must be lowercase letters and numbers so it can be used in an ACR name."
  }
}

variable "location" {
  description = "Azure region. canadacentral keeps the data next to the Bank of Canada source."
  type        = string
  default     = "canadacentral"
}

variable "node_count" {
  description = "Number of nodes in the single pool."
  type        = number
  default     = 2
}

variable "vm_size" {
  description = "VM size for every node."
  type        = string
  default     = "Standard_B2s"
}

variable "kubernetes_version" {
  description = "Optional AKS Kubernetes version. Leave null to take the current default."
  type        = string
  default     = null
}

variable "vnet_address_space" {
  description = "Address space for the virtual network. Distinct from non-prod so both can live in one subscription."
  type        = string
  default     = "10.30.0.0/16"
}

variable "aks_subnet_prefix" {
  description = "Address prefix for the AKS node subnet."
  type        = string
  default     = "10.30.0.0/24"
}
