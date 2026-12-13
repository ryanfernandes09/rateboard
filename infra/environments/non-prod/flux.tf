# Flux controllers reconcile the non-prod overlay from an OCI artifact in ACR.
# The repository uses SHA-256 Git objects, which these controllers cannot clone.
# ingress-nginx and cert-manager stay installed outside Flux.

resource "azurerm_kubernetes_cluster_extension" "flux" {
  name           = "flux"
  cluster_id     = module.aks.cluster_id
  extension_type = "microsoft.flux"

  configuration_settings = {
    "image-automation-controller.enabled" = "true"
    "image-reflector-controller.enabled"  = "true"
    "useKubeletIdentity"                  = "true"
  }
}
