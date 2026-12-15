# Rateboard

Rateboard shows the Bank of Canada policy interest rate: the current rate, whether it last went up or down, and how it has changed over time. The same page shows the next announcement and a small set of related official figures.

Open [https://rateboard.wigyarn.com](https://rateboard.wigyarn.com). No account is required.

## Problem

Teams need a simple, reliable way to surface Bank of Canada policy rate data *AND* Statistics Canada CPI data on the same page.

## Approach

End-to-end ownership of a small monorepo: Terraform-provisioned AKS, GitHub Actions CI, GitOps CD using Flux, Kubernetes manifests, a frontend and backend with caching, valid ssl certificates and an observability dashboard.
## Outcome

Live service at [https://rateboard.wigyarn.com](https://rateboard.wigyarn.com), with availability at [https://rateboard.wigyarn.com/healthz](https://rateboard.wigyarn.com/healthz). The path from infrastructure through the running application is the same one described below.

## What this demonstrates

- Infrastructure as Code with Terraform and Azure
- CI/CD with GitHub Actions and Flux
- Kubernetes deployment and reliability patterns.
- Observability, including a health endpoint and Prometheus metrics
- End-to-end ownership of a multi-component system

## Architecture

Terraform in `infra/` creates the non-prod AKS cluster, the container registry, and the Flux extension. GitHub Actions in `.github/workflows/` tests the apps and, on `main`, builds the three images and publishes `k8s/` as an OCI artifact. Flux applies `k8s/overlays/non-prod` from that artifact. ingress-nginx and cert-manager stay outside Flux. Let’s Encrypt issues the certificate for the public host.

The ingress sends `/` to the frontend, `/api` to the backend, and `/healthz` to a separate dashboard. The dashboard stays up when the site pods do not. The backend keeps the latest successful snapshot in memory and serves it if a later fetch fails. Prometheus scrapes the backend and the dashboard reads those series.

```mermaid
graph TD
  User --> Ingress[ingress-nginx]
  LE[Let's Encrypt] --> Ingress
  Ingress --> Frontend
  Ingress --> Backend
  Ingress --> Dashboard
  Frontend --> Backend
  Backend --> Cache
  Backend --> Valet[Bank of Canada Valet]
  Backend --> CPI[Statistics Canada]
  Dashboard --> Prometheus
  Prometheus --> Backend

  Terraform --> AKS
  Actions[GitHub Actions] --> ACR
  Actions --> Manifests[OCI manifests]
  Flux --> Manifests
  Flux --> AKS
  ACR --> AKS
```

| Path | What it holds |
| --- | --- |
| `apps/backend` | FastAPI service. Policy rate, related Bank of Canada series, and CPI. |
| `apps/frontend` | Static site served by nginx. |
| `apps/dashboard` | Availability page at `/healthz`. |
| `k8s/` | Base manifests and the non-prod overlay Flux applies. |
| `clusters/non-prod` | Flux source and reconcile resources. Not part of the OCI artifact. |
| `infra/` | Terraform for the non-prod cluster, registry, and Flux extension. |
| `.github/workflows/` | CI, plus the workflow that publishes images and the manifest artifact. |

## The current rate

The large number at the top is the rate in effect today. Under it, the page shows the date that rate was published, how much it changed from the previous rate, and the date the current rate took effect.

If the latest figures cannot be reached, the page says it is showing the last saved snapshot. Use **Try again** if the page cannot load at all.

Beside the policy rate, the page shows the next announcement date, CORRA, Government of Canada bond yields, the chartered-bank prime rate, the posted 5-year conventional mortgage rate, the Canadian dollar against the US dollar, and the consumer price index.

## History

The chart shows the rate over time. **5Y** is selected when the page opens and covers the last five years. **1Y** switches the chart to the last year.

The line stays flat while the rate is unchanged and steps up or down when the Bank of Canada changes it. The start of the line is the rate already in effect at the beginning of that window. That date is not always a decision date.

## Changes

The table under the chart lists each change in the selected window, newest first. Each row shows the date, the rate after the change, and the size of the move. A positive number is an increase. A negative number is a cut.

## Availability

[https://rateboard.wigyarn.com/healthz](https://rateboard.wigyarn.com/healthz) shows whether the service is up now and what share of the last day it was up. The same page shows request volume, how often those requests fail, and how long they take.

That page is served by the dashboard deployment. It reads Prometheus and does not depend on the frontend or backend pods. The backend’s own `/healthz` is a process check, separate from this page.

## Run locally

Docker Compose builds the backend and frontend and starts Prometheus. The dashboard image is not part of Compose.

```bash
docker compose up --build
```

- Site: [http://127.0.0.1:8080](http://127.0.0.1:8080)
- API: [http://127.0.0.1:8000/api/v1/rate](http://127.0.0.1:8000/api/v1/rate)
- Backend health: [http://127.0.0.1:8000/healthz](http://127.0.0.1:8000/healthz)
- Prometheus: [http://127.0.0.1:9090](http://127.0.0.1:9090)

Backend tests need Python 3.12:

```bash
pip install -r apps/backend/requirements-dev.txt
python -m pytest
```

## Deploy

Non-prod is the only environment applied. Prod Terraform and the prod overlay are present and unused.

1. Apply `infra/environments/non-prod` to create AKS, the registry, and the Flux extension.
2. Install ingress-nginx and cert-manager on the cluster. Leave them out of Flux.
3. Apply `clusters/non-prod` so Flux watches the OCI artifact and reconciles `k8s/overlays/non-prod`.
4. Build `apps/backend`, `apps/frontend`, and `apps/dashboard`, push them to the registry, set those tags in the non-prod overlay, and publish `k8s/` as an OCI artifact tagged `latest`.

`.github/workflows/ci.yml` runs tests, image smoke checks, Kustomize render, and Terraform validate. `.github/workflows/images.yml` is the publish step on `main`. Flux pulls the OCI artifact instead of cloning Git, because this repository stores SHA-256 Git objects and the Flux source controller cannot clone that format. GitHub-hosted runners also fail to check out those commits, so the image workflow does not currently run there. The same publish commands can be run from a clone that already has the repo.

## Configuration

The backend reads these environment variables. Defaults are shown.

| Variable | Default | Purpose |
| --- | --- | --- |
| `BOC_SERIES_ID` | `V39079` | Policy-rate series. |
| `BOC_LOOKBACK_DAYS` | `1825` | How far back to request history. |
| `BOC_VALET_BASE_URL` | `https://www.bankofcanada.ca/valet` | Valet API origin. |
| `CACHE_TTL_SECONDS` | `21600` | How long a successful snapshot is reused before another fetch. Compose sets this to `3600`. |
| `HTTP_TIMEOUT_SECONDS` | `15` | Timeout for upstream requests. |
| `LOG_LEVEL` | `INFO` | Backend log level. |

## Source

The policy rate and the other market figures are published by the Bank of Canada. The consumer price index is published by Statistics Canada. Rateboard is an independent display and is not affiliated with either. The links at the bottom of the page go to the Bank’s terms and to the original series.
