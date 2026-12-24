#!/usr/bin/env bash
# First-time isolated setup for TrackEdge CRM on Hostinger KVM 2 VPS (Ubuntu 24.04).
# Safe by design: touches ONLY /opt/trackedge-crm, DB trackedge_crm, and crm.opexaigen.com.
# Leaves exam-portal, aiqm-spc, kama-demo, and existing PostgreSQL databases untouched.
set -euo pipefail

APP_DIR="/opt/trackedge-crm"
SOURCE_DIR="${APP_DIR}/source"
VENV_DIR="${APP_DIR}/venv"
RUN_DIR="${APP_DIR}/run"
BACKUP_DIR="${APP_DIR}/backups"
ENV_FILE="${APP_DIR}/.env"

APP_USER="trackedge"
DOMAIN="crm.opexaigen.com"
REPO_URL="${REPO_URL:-https://github.com/Aniket182001/CRMTool.git}"
BRANCH="${BRANCH:-main}"

DB_NAME="trackedge_crm"
DB_USER="trackedge_user"

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: Run this script with sudo/root privileges." >&2
  exit 1
fi

echo "==> [1/8] Checking prerequisites (do not restart unrelated services)..."
for cmd in git python3 node npm psql pg_dump nginx systemctl; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "ERROR: Required command '${cmd}' not found on VPS." >&2
    exit 1
  fi
done

echo "==> [2/8] Creating isolated system user '${APP_USER}' and directory structure..."
if ! id -u "${APP_USER}" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "${APP_DIR}" --shell /usr/sbin/nologin "${APP_USER}"
fi
mkdir -p "${APP_DIR}" "${RUN_DIR}" "${BACKUP_DIR}"
chown root:www-data "${APP_DIR}"
chmod 755 "${APP_DIR}"
chown "${APP_USER}:www-data" "${RUN_DIR}"
chmod 770 "${RUN_DIR}"
chown root:root "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "==> [3/8] Cloning/updating TrackEdge CRM source in ${SOURCE_DIR}..."
if [[ ! -d "${SOURCE_DIR}/.git" ]]; then
  git clone --branch "${BRANCH}" "${REPO_URL}" "${SOURCE_DIR}"
else
  git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" fetch origin "${BRANCH}"
  git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" checkout "${BRANCH}"
  git -c safe.directory="${SOURCE_DIR}" -C "${SOURCE_DIR}" pull --ff-only origin "${BRANCH}"
fi
chown -R "${APP_USER}:www-data" "${SOURCE_DIR}"

echo "==> [4/8] Setting up isolated PostgreSQL database '${DB_NAME}' and role '${DB_USER}'..."
DB_PASSWORD="${TRACKEDGE_DB_PASSWORD:-}"
if [[ -z "${DB_PASSWORD}" ]] && [[ ! -f "${ENV_FILE}" ]]; then
  # Alphanumeric hex avoids URL-encoding pitfalls inside DATABASE_URL
  DB_PASSWORD="$(openssl rand -hex 24)"
fi

if [[ -n "${DB_PASSWORD}" ]]; then
  sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${DB_USER}') THEN
    CREATE ROLE ${DB_USER} WITH LOGIN PASSWORD '${DB_PASSWORD}';
  END IF;
END
\$\$;
SQL
fi

if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1; then
  sudo -u postgres createdb -O "${DB_USER}" "${DB_NAME}"
fi

echo "==> [5/8] Creating production ${ENV_FILE} (if missing)..."
if [[ ! -f "${ENV_FILE}" ]]; then
  if [[ -z "${DB_PASSWORD}" ]]; then
    echo "ERROR: ${ENV_FILE} does not exist and DB_PASSWORD is empty." >&2
    exit 1
  fi
  SECRET_KEY_VALUE="$(openssl rand -hex 32)"
  cat > "${ENV_FILE}" <<ENV
APP_NAME=TrackEdge
ENVIRONMENT=production
DEBUG=False
API_V1_STR=/api/v1

SECRET_KEY=${SECRET_KEY_VALUE}
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=480

COOKIE_SECURE=True
COOKIE_SAMESITE=lax

DATABASE_URL=postgresql+asyncpg://${DB_USER}:${DB_PASSWORD}@127.0.0.1:5432/${DB_NAME}

CORS_ORIGINS=https://${DOMAIN}
TRUSTED_HOSTS=${DOMAIN}
FORWARDED_ALLOW_IPS=*
ENV
  chown "${APP_USER}:${APP_USER}" "${ENV_FILE}"
  chmod 600 "${ENV_FILE}"
  echo "Created ${ENV_FILE} with generated SECRET_KEY and PostgreSQL credentials."
else
  echo "Preserving existing ${ENV_FILE}."
fi

echo "==> [6/8] Creating Python venv, installing backend dependencies, and running Alembic migrations..."
if [[ ! -d "${VENV_DIR}" ]]; then
  python3 -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/pip" install --upgrade pip
"${VENV_DIR}/bin/pip" install -r "${SOURCE_DIR}/backend/requirements.txt"
chown -R "${APP_USER}:${APP_USER}" "${VENV_DIR}"

sudo -u "${APP_USER}" bash -c "
  set -euo pipefail
  set -a
  source '${ENV_FILE}'
  set +a
  cd '${SOURCE_DIR}/backend'
  '${VENV_DIR}/bin/python' -m alembic upgrade head
"

echo "==> [7/8] Building frontend production bundle (same-origin /api/v1)..."
(
  cd "${SOURCE_DIR}/frontend"
  npm ci
  VITE_API_BASE_URL=/api/v1 npm run build
)
# Ensure Nginx (www-data) can traverse directories and read compiled frontend/dist
chmod o+rx "${SOURCE_DIR}" "${SOURCE_DIR}/frontend"
chmod -R a+rX "${SOURCE_DIR}/frontend/dist"

echo "==> [8/8] Installing systemd unit and Nginx vhost..."
cp "${SOURCE_DIR}/deploy/systemd/trackedge-crm.service" /etc/systemd/system/trackedge-crm.service
systemctl daemon-reload
systemctl enable trackedge-crm.service
systemctl restart trackedge-crm.service

cp "${SOURCE_DIR}/deploy/nginx/${DOMAIN}.conf" "/etc/nginx/sites-available/${DOMAIN}"
ln -sfn "/etc/nginx/sites-available/${DOMAIN}" "/etc/nginx/sites-enabled/${DOMAIN}"
nginx -t
systemctl reload nginx

echo "==> Verifying local Unix socket health check..."
sleep 2
curl --fail --silent --show-error \
  --unix-socket "${RUN_DIR}/trackedge-crm.sock" \
  -H "Host: ${DOMAIN}" \
  "http://localhost/api/v1/health"
echo ""
echo "Setup complete!"
echo "Next steps:"
echo "  1. Point DNS A record for ${DOMAIN} to this VPS IP."
echo "  2. Enable HTTPS: sudo certbot --nginx -d ${DOMAIN}"
echo "  3. Bootstrap first admin: see ${SOURCE_DIR}/deploy/DEPLOYMENT.md"
