variable "environment" {
  description = "Short environment name, lowercase letters and numbers only."
  type        = string
}

variable "location" {
  description = "Azure region for the virtual network."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group that holds the network."
  type        = string
}

variable "address_space" {
  description = "VNet address space. Must not overlap the AKS service or pod CIDRs."
  type        = string
  default     = "10.20.0.0/16"
}

variable "subnet_prefix" {
  description = "Node subnet. Overlay networking means pods do not consume these addresses."
  type        = string
  default     = "10.20.0.0/24"
}

variable "tags" {
  description = "Tags applied to network resources."
  type        = map(string)
  default     = {}
}
