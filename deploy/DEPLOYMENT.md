# TrackEdge CRM — Hostinger KVM 2 VPS Deployment Runbook

**Target Hostname:** `https://crm.opexaigen.com`  
**VPS Profile (from `AIQM_VPS_Architecture_Reference.docx`):** Ubuntu 24.04.4 LTS · Nginx (`80/443`) · PostgreSQL 16 (`127.0.0.1:5432`)

---

## 1. Isolation Guarantees (Zero Impact on Existing Services)

TrackEdge CRM is isolated across every layer so existing workloads stay untouched:

| Layer | Existing Services | TrackEdge CRM (New) |
|---|---|---|
| Directory | `/opt/exam-portal`, `/opt/aiqm-spc`, `/opt/kama-demo` | `/opt/trackedge-crm` |
| Systemd / Process | `exam-portal.service`, `aiqm-spc.service`, PM2 `:3002` | `trackedge-crm.service` (`trackedge` user) |
| Unix Socket / Port | `exam-portal.sock`, `aiqm-spc.sock`, `127.0.0.1:3002` | `/opt/trackedge-crm/run/trackedge-crm.sock` |
| PostgreSQL DB & Role | `exam_portal` (`postgres`), `spc_db` (`spc_user`) | `trackedge_crm` (`trackedge_user`) |
| Nginx VHost | `*.aiqmanalytics.com` | `/etc/nginx/sites-available/crm.opexaigen.com` |

---

## 2. Pre-Flight Checklist (Before First Deploy)

### A. Push Latest Code to GitHub
From your local workstation, ensure the repository is clean and pushed to `origin`:
```powershell
git status
# Commit your latest changes and push to GitHub (origin: Aniket182001/CRMTool.git)
```
*(Do **not** commit `.env`, `test.db`, or local SQLite smoke databases.)*

### B. Verify VPS Pre-Conditions (Read-Only Checks)
SSH into the VPS and verify there are no naming collisions:
```bash
sudo systemctl status nginx postgresql --no-pager
sudo ls -la /opt /etc/nginx/sites-enabled
sudo -u postgres psql -c "\l"
node -v && npm -v && python3 -V
```
If `node` is not installed yet on the VPS (needed only at deploy time for `npm run build`), install Node 20+ LTS before running setup.

### C. DNS Record
In your DNS panel for `opexaigen.com`, point an `A` record for `crm` (`crm.opexaigen.com`) to your Hostinger KVM 2 VPS public IPv4 address.  
*(If using Cloudflare, leave the proxy DNS-only / grey cloud temporarily while issuing the Certbot SSL certificate, then enable Full (Strict) if desired.)*

---

## 3. First-Time VPS Provisioning

Run the isolated provisioning script directly from the cloned repo or copy it once:

```bash
sudo git clone https://github.com/Aniket182001/CRMTool.git /opt/trackedge-crm/source
sudo bash /opt/trackedge-crm/source/deploy/scripts/vps-first-time-setup.sh
```

What this script does cleanly:
1. Creates unprivileged system user `trackedge` and `/opt/trackedge-crm/{run,backups}`.
2. Creates PostgreSQL database `trackedge_crm` owned by `trackedge_user`.
3. Generates `/opt/trackedge-crm/.env` (`chmod 600`) with a 64-char `SECRET_KEY`, `ENVIRONMENT=production`, `CORS_ORIGINS=https://crm.opexaigen.com`, and `TRUSTED_HOSTS=crm.opexaigen.com`.
4. Creates `/opt/trackedge-crm/venv`, installs `backend/requirements.txt`, and runs `alembic upgrade head`.
5. Builds `frontend/dist` with `VITE_API_BASE_URL=/api/v1` (Nginx serves static assets directly).
6. Installs & starts `trackedge-crm.service` (3 Gunicorn `UvicornWorker` processes on Unix socket).
7. Enables `/etc/nginx/sites-available/crm.opexaigen.com`, validates with `nginx -t`, and runs `systemctl reload nginx`.

---

## 4. Enable HTTPS (Required for Secure Cookies)

Once `crm.opexaigen.com` resolves to the VPS IP:

```bash
sudo certbot --nginx -d crm.opexaigen.com
sudo nginx -t && sudo systemctl reload nginx
```

Verify public HTTPS and health check:
```bash
curl -fsS https://crm.opexaigen.com/api/v1/health
```
Expected response:
```json
{"status":"healthy","service":"TrackEdge","environment":"production","database":"connected"}
```

*(Note: Swagger/ReDoc docs `/api/v1/docs` and `/api/v1/openapi.json` are automatically disabled when `ENVIRONMENT=production`.)*

---

## 5. Bootstrap Initial System & Admin Account

Each deployment runs as a single CRM system for one customer. Initialize the single system record and first admin of the system without hardcoding secrets in Git or shell history:

```bash
sudo -u trackedge bash -c '
  set -a
  source /opt/trackedge-crm/.env
  set +a
  cd /opt/trackedge-crm/source/backend
  /opt/trackedge-crm/venv/bin/python scripts/bootstrap_admin.py \
    --system-name "TrackEdge CRM" \
    --system-slug "default" \
    --name "System Admin" \
    --email "admin@opexaigen.com"
'
```
(`--system-name` and `--system-slug` default to `"TrackEdge CRM"` and `"default"` and can be omitted on new deployments; `--org-name`/`--org-slug` remain supported aliases.)
The script prompts interactively for the admin password (min 8 chars) via `getpass` unless `TRACKEDGE_ADMIN_PASSWORD` is exported. It is idempotent and can also rotate an admin password with `--reset-password`.

> **Upgrading an existing multi-organization database:** Revision `c4d5e6f7a8b9` (`enforce_single_system_installation`) refuses to run if more than one row exists in `organizations`, leaving data untouched until you split each organization into its own copy or consolidate into one record. Take a `pg_dump` backup first (`deploy/scripts/deploy.sh` does this automatically).

---

## 6. Ongoing Updates (Repeatable Safe Deploy)

After pushing updates to `main`, SSH into the VPS and run:

```bash
sudo bash /opt/trackedge-crm/source/deploy/scripts/deploy.sh
```

`deploy.sh` automatically:
- Backs up & verifies `pg_dump trackedge_crm` to `/opt/trackedge-crm/backups/` (keeping last 14 snapshots).
- Pulls `origin/main` cleanly.
- Updates Python dependencies & runs `alembic upgrade head`.
- Rebuilds `frontend/dist`.
- Restarts **only** `trackedge-crm.service` and verifies `/api/v1/health`.

*(If `deploy/nginx/crm.opexaigen.com.conf` or `deploy/systemd/trackedge-crm.service` changed, copy the updated file and run `nginx -t && systemctl reload nginx` or `systemctl daemon-reload && systemctl restart trackedge-crm.service`.)*

---

## 7. Quick Troubleshooting & Rollback

- **View service logs:** `sudo journalctl -u trackedge-crm.service -n 100 --no-pager`
- **Check socket & permissions:** `ls -la /opt/trackedge-crm/run/trackedge-crm.sock` (must be `srw-rw---- trackedge www-data`)
- **Nginx error log:** `sudo tail -n 50 /var/log/nginx/error.log`
- **Rollback code:** `sudo git -C /opt/trackedge-crm/source checkout <previous-commit> && sudo systemctl restart trackedge-crm.service`
- **Restore DB backup (emergency):** `gunzip -c /opt/trackedge-crm/backups/<backup>.sql.gz | sudo -u postgres psql trackedge_crm`
