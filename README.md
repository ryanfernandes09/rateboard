# Rateboard

Rateboard shows the Bank of Canada policy interest rate (Valet series V39079), the latest change, and the decision history.

The site is [https://rateboard.wigyarn.com](https://rateboard.wigyarn.com).

## Public endpoints

- Site: https://rateboard.wigyarn.com
- Current rate: https://rateboard.wigyarn.com/api/v1/rate
- History: https://rateboard.wigyarn.com/api/v1/history
- Observability: https://rateboard.wigyarn.com/healthz

`/healthz` is the Prometheus UI. The ingress sends that path to the Prometheus service, so the dashboard stays available when the frontend and backend pods are down. Prometheus scrapes the backend at `/metrics`. The alerts cover a missed scrape, an empty cache, a snapshot older than a day, and repeated Valet errors. They show up in that UI. Nothing pages from them.

## DNS and certificates

`wigyarn.com` is registered at Squarespace. `rateboard.wigyarn.com` is an A record to the ingress load balancer, `20.175.239.101`.

Squarespace does not accept a wildcard host, so each new name is its own A record to that address. cert-manager issues a Let's Encrypt certificate for any Ingress host under `wigyarn.com` once the name resolves.

## Behavior

The backend loads the live series on startup. `/readyz` returns 503 until that fetch succeeds. If a later refresh fails, the API keeps serving the last good snapshot and sets `X-Rateboard-Stale: true`.

## Run locally

```bash
docker compose up --build
```

- Site: http://localhost:8080
- API: http://localhost:8000/api/v1/rate
- Metrics: http://localhost:8000/metrics
- Prometheus: http://localhost:9090

Local Prometheus is not behind the public `/healthz` path.

## Tests

Python 3.12 matches the backend image.

```bash
pip install -r apps/backend/requirements-dev.txt
python -m pytest
```

## Repository

- `apps/backend` — FastAPI. It caches the series and exposes the rate, history, health, and metrics endpoints.
- `apps/frontend` — static page served by nginx. In Docker Compose, nginx proxies `/api` to the backend.
- `infra` — Terraform for a small AKS cluster, a Basic registry, and a virtual network. Non-prod is `10.20.0.0/16`. The prod network, not deployed, is `10.30.0.0/16`.
- `k8s` — Kustomize manifests for the site, Prometheus, and the ingress. ingress-nginx and cert-manager are installed with Helm.
- `.github/workflows` — CI tests the backend, builds both images, renders the manifests, and validates Terraform. Deploy is a manual workflow.

## Azure

The live environment is subscription `wigyarn`, resource group `rg-rateboard-nonprod`, cluster `aks-rateboard-nonprod`, in Canada Central. It is two `Standard_B2s` nodes on the AKS Free tier, plus a Basic registry. Log Analytics and other paid add-ons are off.

```bash
terraform -chdir=infra/environments/non-prod init
terraform -chdir=infra/environments/non-prod apply
kubectl kustomize k8s/overlays/non-prod
```

The registry name includes a random suffix, so read it from the Terraform output. The deploy workflow retags `rateboard-backend:local` and `rateboard-frontend:local` to that registry and the git SHA, then waits until the backend, frontend, and Prometheus roll out. The backend rollout stays pending while the Valet fetch is failing, because `/readyz` reports the cache.

GitHub Actions uses a service principal with Contributor on the resource group and `AcrPush` on the registry, stored as `AZURE_CREDENTIALS`. The first deploy can install ingress-nginx and cert-manager.
