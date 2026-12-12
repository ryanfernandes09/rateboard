# Rateboard

Rateboard shows the Bank of Canada policy interest rate (Valet series V39079), the latest change, and the decision history.

## Layout

- `apps/backend` — FastAPI service. It caches the Valet series and exposes `/api/v1/rate`, `/api/v1/history`, `/healthz`, `/readyz`, and `/metrics`.
- `apps/frontend` — static page served by nginx. In Docker Compose, nginx proxies `/api` to the backend.
- `infra` — Terraform for a small Azure Kubernetes Service cluster, a Basic registry, and a virtual network. Non-prod and prod are separate resource groups with the same two-node shape.
- `k8s` — Kustomize manifests for the site and Prometheus. Ingress and cert-manager values are installed separately.
- `.github/workflows` — CI tests the backend, builds both images, renders the manifests, and validates Terraform. Deploy is a manual workflow.

## Run locally

```bash
docker compose up --build
```

- Site: http://localhost:8080
- API: http://localhost:8000/api/v1/rate
- Metrics: http://localhost:8000/metrics
- Prometheus: http://localhost:9090

The backend loads the live Valet series on startup. `/readyz` returns 503 until that fetch succeeds. If a later refresh fails, the API keeps serving the last good snapshot and sets `X-Rateboard-Stale: true`.

## Tests

Python 3.12 matches the backend image.

```bash
pip install -r apps/backend/requirements-dev.txt
python -m pytest
```

## Kubernetes

```bash
kubectl kustomize k8s/overlays/non-prod
```

The rendered deployments use `rateboard-backend:local` and `rateboard-frontend:local`. The deploy workflow rewrites those to the environment registry and the git SHA.

Prometheus runs in the `rateboard` namespace and scrapes `backend:8000/metrics`. It stays off the public ingress.

```bash
kubectl -n rateboard port-forward svc/prometheus 9090:9090
```

The ingress expects ingress-nginx and a cert-manager ClusterIssuer named `letsencrypt-prod`. Put a real email in `k8s/ingress/cluster-issuers.yaml` before applying that file. The hostnames in the overlays are `nonprod.rateboard.example.com` and `prod.rateboard.example.com`; change them to a domain you control.

Alerts in `k8s/base/prometheus/rules.yml` cover a missed scrape, an empty cache, a snapshot older than a day, and repeated Valet errors. They show up in the Prometheus UI. Nothing pages from them yet.

## Azure

```bash
terraform -chdir=infra/environments/non-prod init
terraform -chdir=infra/environments/non-prod apply
```

Prod is the same command under `infra/environments/prod`. Its network is `10.30.0.0/16`. Non-prod stays on `10.20.0.0/16`, so both environments can exist in one subscription. Sign in with the Azure CLI, or set `ARM_*` variables.

Terraform prints the resource group, cluster name, registry login server, and the `az aks get-credentials` command. The registry name includes a random suffix, so read it from the output after apply.

## Deploy from GitHub Actions

Run the **Deploy** workflow and choose `nonprod` or `prod`. Enable bootstrap on the first run to install ingress-nginx and cert-manager. Cluster issuers are left for you to apply after the email is set.

Store `AZURE_CREDENTIALS` as a repository secret (or on the `nonprod` and `prod` GitHub environments). The JSON comes from a service principal that can manage the resource group. Contributor on the group can read the cluster admin kubeconfig. Pushing images also needs `AcrPush` on the registry:

```bash
az ad sp create-for-rbac --name rateboard-gha --role contributor \
  --scopes /subscriptions/<subscription-id>/resourceGroups/rg-rateboard-nonprod \
  --sdk-auth

az role assignment create \
  --assignee <app-id> \
  --role AcrPush \
  --scope "$(az acr show --resource-group rg-rateboard-nonprod --name <acr-name> --query id -o tsv)"
```

Repeat the scope for `rg-rateboard-prod` when that environment exists. The workflow finds the registry in the resource group, builds both images, pushes them with the commit SHA as the tag, and waits until the backend, frontend, and Prometheus roll out. The backend rollout stays pending while the Valet fetch is failing, because `/readyz` reports the cache.
