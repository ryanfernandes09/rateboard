# Flux reconciles the app overlay and commits new image tags.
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

resource "azurerm_kubernetes_flux_configuration" "rateboard" {
  name       = "rateboard"
  cluster_id = module.aks.cluster_id
  namespace  = "flux-system"
  scope      = "cluster"

  git_repository {
    url                      = "https://github.com/ryanfernandes09/rateboard"
    reference_type           = "branch"
    reference_value          = "main"
    sync_interval_in_seconds = 60
    timeout_in_seconds       = 120
  }

  kustomizations {
    name                       = "flux-config"
    path                       = "./clusters/non-prod"
    sync_interval_in_seconds   = 60
    retry_interval_in_seconds  = 60
    timeout_in_seconds         = 300
    garbage_collection_enabled = true
    wait                       = false
  }

  depends_on = [azurerm_kubernetes_cluster_extension.flux]
}
