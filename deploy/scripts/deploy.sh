#!/usr/bin/env bash
# Safe, zero-surprise deployment script for TrackEdge CRM on Hostinger KVM 2 VPS.
# Mirrors Section 12 of AIQM_VPS_Architecture_Reference.docx:
#   1. Identify commit  2. Fresh verified pg_dump backup  3. Pull release
#   4. Migrate DB       5. Build frontend                6. Restart ONLY trackedge-crm.service
#   7. Leave Exam Portal, SPC, KAMA, and Postgres untouched  8. Health smoke test
set -euo pipefail

APP_DIR="/opt/trackedge-crm"
SOURCE_DIR="${APP_DIR}/source"
VENV_DIR="${APP_DIR}/venv"
RUN_DIR="${APP_DIR}/run"
BACKUP_DIR="${APP_DIR}/backups"
ENV_FILE="${APP_DIR}/.env"

APP_USER="trackedge"
SERVICE_NAME="trackedge-crm.service"
DOMAIN="crm.opexaigen.com"
BRANCH="${BRANCH:-main}"
DB_NAME="trackedge_crm"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.sql.gz"

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: Run deploy.sh with sudo/root privileges." >&2
  exit 1
fi

echo "==> [1/7] Recording current deployed commit..."
OLD_COMMIT="$(git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" rev-parse --short HEAD)"
echo "Current commit: ${OLD_COMMIT}"

echo "==> [2/7] Taking & verifying PostgreSQL backup of '${DB_NAME}' ONLY..."
mkdir -p "${BACKUP_DIR}"
sudo -u postgres pg_dump "${DB_NAME}" | gzip > "${BACKUP_FILE}"
gzip -t "${BACKUP_FILE}"
echo "Verified backup: ${BACKUP_FILE} ($(du -h "${BACKUP_FILE}" | cut -f1))"

# Retain latest 14 backups to protect KVM disk space
ls -1t "${BACKUP_DIR}/${DB_NAME}_"*.sql.gz 2>/dev/null | tail -n +15 | xargs -r rm -f

echo "==> [3/7] Pulling latest release from origin/${BRANCH}..."
git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" fetch origin "${BRANCH}"
git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" checkout "${BRANCH}"
git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" pull --ff-only origin "${BRANCH}"
NEW_COMMIT="$(git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" rev-parse --short HEAD)"
echo "Target commit: ${NEW_COMMIT}"

echo "==> [4/7] Updating backend dependencies & running Alembic migrations..."
"${VENV_DIR}/bin/pip" install -r "${SOURCE_DIR}/backend/requirements.txt"
sudo -u "${APP_USER}" bash -c "
  set -euo pipefail
  set -a
  source '${ENV_FILE}'
  set +a
  cd '${SOURCE_DIR}/backend'
  '${VENV_DIR}/bin/python' -m alembic upgrade head
"

echo "==> [5/7] Building frontend production assets..."
(
  cd "${SOURCE_DIR}/frontend"
  npm ci
  VITE_API_BASE_URL=/api/v1 npm run build
)
chown -R "${APP_USER}:www-data" "${SOURCE_DIR}"
chmod o+rx "${SOURCE_DIR}" "${SOURCE_DIR}/frontend"
chmod -R a+rX "${SOURCE_DIR}/frontend/dist"

echo "==> [6/7] Restarting ONLY ${SERVICE_NAME}..."
systemctl restart "${SERVICE_NAME}"
systemctl is-active --quiet "${SERVICE_NAME}"

echo "==> [7/7] Running health smoke tests..."
sleep 2
curl --fail --silent --show-error \
  --unix-socket "${RUN_DIR}/trackedge-crm.sock" \
  -H "Host: ${DOMAIN}" \
  "http://localhost/api/v1/health"
echo ""

if curl --fail --silent --show-error --max-time 10 "https://${DOMAIN}/api/v1/health" >/dev/null 2>&1; then
  echo "Public HTTPS health check passed: https://${DOMAIN}/api/v1/health"
else
  echo "NOTE: https://${DOMAIN}/api/v1/health did not respond yet (check DNS/Certbot if pre-SSL)."
fi

echo "Deploy complete (${OLD_COMMIT} -> ${NEW_COMMIT}). Exam Portal, SPC, and KAMA were not modified."
