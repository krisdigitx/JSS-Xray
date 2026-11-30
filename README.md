# jss-xray

Self-hosted Amazon.co.uk order search application.

It reads TikTok Shop orders and their seller notes, extracts Amazon order IDs and purchase costs, and displays profitability in a searchable web UI. Gmail scanning is disabled.

## Repository responsibilities

This repository owns:
- FastAPI backend
- Amazon.co.uk email parser
- TikTok order and seller-note ingestion
- PostgreSQL schema/models
- React/Next.js frontend
- Docker images
- Helm chart
- GitHub Actions that test, build and push images to Docker Hub

Your separate `home-lab` repository should own:
- ArgoCD `Application`
- environment-specific Helm values
- Vault/Vault Secrets Operator configuration
- MetalLB IPs
- ingress/DNS
- monitoring policy

## Images

GitHub Actions pushes:

- `<dockerhub-user>/jss-xray-backend:<tag>`
- `<dockerhub-user>/jss-xray-frontend:<tag>`

For `main`, it also publishes `latest`. Every build is tagged with the Git SHA.

## GitHub repository secrets

Create these in **Settings -> Secrets and variables -> Actions**:

- `DOCKERHUB_USERNAME`
- `DOCKERHUB_TOKEN`

Use a Docker Hub access token, not your Docker Hub password.

## Legacy Gmail OAuth

Gmail scanning is retired; these credentials are no longer required. The following setup is retained for historical reference:

- `GMAIL_CLIENT_ID`
- `GMAIL_CLIENT_SECRET`
- `GMAIL_REFRESH_TOKEN`

Create an OAuth client in Google Cloud, enable Gmail API, and run:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python ../scripts/generate_gmail_token.py
```

The script requests only `https://www.googleapis.com/auth/gmail.readonly`.

Store the resulting values in Vault for Kubernetes. Never commit them.

## Local development

Create `.env` from `.env.example`, then:

```bash
docker compose up --build
```

Open:
- UI: `http://localhost:3000`
- API docs: `http://localhost:8000/docs`

Run tests:

```bash
cd backend
pip install -r requirements.txt
pytest
```

## Helm

The reusable chart is under:

```text
deploy/helm/jss-xray
```

Your `home-lab` ArgoCD Application can use this chart from this repository and `$values` from `home-lab`.

Example multi-source ArgoCD application:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: jss-xray
  namespace: argocd
spec:
  project: default
  sources:
    - repoURL: https://github.com/YOUR_GITHUB_USER/jss-xray.git
      targetRevision: main
      path: deploy/helm/jss-xray
      helm:
        valueFiles:
          - $values/apps/jss-xray/values.yaml
    - repoURL: https://github.com/YOUR_GITHUB_USER/home-lab.git
      targetRevision: main
      ref: values
  destination:
    server: https://kubernetes.default.svc
    namespace: jss-xray
  syncPolicy:
    automated:
      prune: true
      selfHeal: true
    syncOptions:
      - CreateNamespace=true
```

Example `home-lab/apps/jss-xray/values.yaml`:

```yaml
backend:
  image:
    repository: YOUR_DOCKERHUB_USER/jss-xray-backend
    tag: sha-REPLACE_ME

frontend:
  image:
    repository: YOUR_DOCKERHUB_USER/jss-xray-frontend
    tag: sha-REPLACE_ME
  service:
    type: LoadBalancer
    loadBalancerIP: 192.168.1.230

existingSecret: jss-xray-secrets

postgresql:
  persistence:
    storageClass: local-path
    size: 10Gi
```

The Kubernetes secret named by `existingSecret` must contain:

```text
POSTGRES_PASSWORD
```

The chart constructs `DATABASE_URL` internally.

## Gmail sync

Gmail scanning is disabled. Both Helm values files set `gmailSync.enabled: false`,
so ArgoCD removes the scheduled Gmail jobs on deployment. The legacy
`python -m app.sync` command returns a disabled status without contacting Gmail,
and `POST /api/sync` returns HTTP 410. Existing imported records are preserved.
Use the TikTok sync button or scheduled TikTok jobs instead.

## Security

- Do not put OAuth credentials in Git.
- Do not expose PostgreSQL outside the cluster.
- Keep the UI on LAN until authentication is added.
- Pin production deployments to immutable `sha-*` image tags.


## TikTok Shop + Amazon profitability (v2)

JSS XRay can now reconcile TikTok Shop orders with Amazon purchases. The TikTok order note is inspected for an Amazon order ID in the form `123-1234567-1234567`; the Amazon purchase cost comes exclusively from the explicit `Price:` in the TikTok seller note. The note price is the whole-order cost and is not multiplied by quantity. TikTok finance APIs provide estimated or settled earnings, so estimated profit is `TikTok earnings - effective Amazon purchase cost`.

The first enabled TikTok integration is **Polaris Zone**. Configure the Kubernetes secret `jss-xray-tiktok-polaris-zone` with `TIKTOK_APP_KEY`, `TIKTOK_APP_SECRET`, and either an existing access/refresh token pair or complete the seller OAuth callback at `/api/tiktok/oauth/callback`. `TIKTOK_SHOP_CIPHER` is optional. OAuth requires `TIKTOK_OAUTH_STATE`. The Helm chart runs TikTok sync every 15 minutes by default.

Dashboard features include matched and unmatched TikTok orders, TikTok estimated/settled earnings, note-derived Amazon purchase cost, estimated profit, monthly totals, refunds/cancellations, and per-shop last synchronization status.

Required TikTok scopes for the full view are seller authorization information, seller order information, and seller finance information.


### Multiple TikTok shops

The order dashboard supports Polaris Zone, Tauri Royale, and JSS Traders through
its shop selector. Status, date, search, and attention filters remain selected
when switching shops. Manual sync targets the selected shop; each enabled shop
also has its own scheduled sync job.

Before deploying, provision these Kubernetes secrets with each shop's own
`TIKTOK_APP_KEY`, `TIKTOK_APP_SECRET`, and access/refresh tokens (and
`TIKTOK_SHOP_CIPHER` when available):

- `jss-xray-tiktok-polaris-zone`
- `jss-xray-secrets`
- `jss-xray-jss-traders`

The API imports Tauri Royale and JSS Traders credentials with `TAURI_ROYALE_`
and `JSS_TRADERS_` prefixes respectively; their CronJobs use unprefixed credentials
from their individual secrets. A successful sync creates/enables the shop record.
The product monitor remains scoped to Polaris Zone.

### OAuth with the shared ISV application

Keep Polaris Zone's existing application key and secret in
`jss-xray-tiktok-polaris-zone`. Set the same ISV `TIKTOK_APP_KEY` and
`TIKTOK_APP_SECRET` in both `jss-xray-secrets` (Tauri Royale) and
`jss-xray-jss-traders`. Access tokens, refresh tokens, and shop ciphers must
remain specific to each shop; do not copy these between secrets.

Set a different long random `TIKTOK_OAUTH_STATE` in each of the three secrets.
Use the intended shop's exact state in its seller authorization URL. The API
matches state to exactly one shop before exchanging the code with that shop's
application credentials. Missing, unknown, or duplicated states are rejected.
Both applications use `/api/tiktok/oauth/callback` as their callback path.
For local API configuration the ISV settings use `TAURI_ROYALE_TIKTOK_*` and
`JSS_TRADERS_TIKTOK_*`; Kubernetes supplies these prefixes automatically.

The callback verifies an existing shop's stored TikTok ID. For first
connection, it requires an exact, unique match to the configured shop name;
a sole shop with a different name is rejected. Only the validated shop's
database tokens are updated. Sync reads those tokens from the database.
These configured states are reusable routing secrets, not expiring, single-use
OAuth sessions; rotate a shop's state after authorization for stricter replay
protection. Deploy the updated API and configure the states before retrying
Tauri Royale authorization.

### Required seller note format

```text
Order # 123-1234567-1234567
Price: £12.50
```

The price is the total Amazon purchase cost for this TikTok order, not a unit
price. Existing Gmail prices are ignored. An order needs attention when its
note is missing a valid Amazon order ID or an explicit price. Changes to notes
are picked up when TikTok returns the order on a subsequent sync. Previously
stored notes are used immediately without importing Gmail history again.
