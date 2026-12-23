# TrackEdge - Multi-User ERP

TrackEdge is a multi-user ERP system being developed for AIQM to manage prospective students, leads, follow-ups, and enrollments with strict multi-user authorization and tenant isolation.

---

## Architecture Overview

* **Frontend:** React + TypeScript + Vite + Tailwind CSS
* **Backend:** Python + FastAPI + Uvicorn
* **Database & ORM:** PostgreSQL / SQLite (for offline dev/test) + SQLAlchemy (Asyncio)
* **Migrations:** Alembic
* **Automated Tests:** Pytest + Pytest-Asyncio + HTTPX
* **Deployment Target:** Hostinger KVM 2 Linux VPS

---

## Directory Structure

```
├── .env.example              # Template environment variables
├── .gitignore                # Git ignore rules for secrets, dependencies, & builds
├── README.md                 # Project documentation and developer guide
├── docker-compose.yml        # PostgreSQL service for local development
├── Draft/                    # Preserved reference materials (PPTX, JSX prototype)
│   ├── Ages Edu ERP.pptx
│   └── ages_edu_erp (1).jsx
├── frontend/                 # React + TypeScript + Vite frontend application
│   ├── src/
│   │   ├── App.tsx           # Health check consumer & foundation dashboard
│   │   ├── main.tsx
│   │   └── index.css         # Tailwind CSS styling
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
└── backend/                  # FastAPI backend application
    ├── alembic/              # Database migration definitions
    │   ├── versions/         # Migration revision scripts
    │   └── env.py
    ├── alembic.ini           # Alembic configuration
    ├── app/
    │   ├── api/v1/           # API endpoints (health check, v1 router)
    │   ├── core/             # Settings & database session setup
    │   ├── models/           # SQLAlchemy model definitions
    │   └── main.py           # FastAPI entrypoint & CORS configuration
    ├── tests/                # Automated backend test suite
    ├── pytest.ini            # Pytest configuration
    └── requirements.txt      # Backend Python dependencies
```

---

## Local Development Setup

### Prerequisites
* Python 3.12+
* Node.js v20+ / npm v10+
* (Optional) Docker for running local PostgreSQL

### 1. Environment Configuration

Copy the example configuration to `.env`:
```bash
cp .env.example .env
```

### 2. Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations
python -m alembic upgrade head

# Start the FastAPI backend server
uvicorn app.main:app --reload --port 8000
```
Backend API will be accessible at:
* Documentation (Swagger UI): `http://localhost:8000/api/v1/docs`
* Health Check: `http://localhost:8000/api/v1/health`

### 3. Running Backend Tests

```bash
cd backend
python -m pytest
```

### 4. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Build for production
npm run build

# Start local dev server
npm run dev
```
Frontend development server will be accessible at `http://localhost:5173`.

---

## Database Migrations

To generate a new database migration:
```bash
cd backend
python -m alembic revision --autogenerate -m "describe_changes"
```

To apply migrations in local development:
```bash
cd backend
python -m alembic upgrade head
```

---

## Controlled Production Deployment and Migration Procedure

Production deployments must follow a deliberate, step-by-step procedure to guarantee schema safety and data persistence. Do **not** execute database migrations automatically on application startup.

1. **Configure and Validate Environment Variables:**
   - Ensure `ENVIRONMENT=production` and `DEBUG=False`.
   - Set a cryptographically secure `SECRET_KEY` (minimum 32 characters).
   - Set `DATABASE_URL` with an asynchronous PostgreSQL driver: `postgresql+asyncpg://<user>:<password>@<host>:<port>/<dbname>`. SQLite is strictly rejected in production.
   - Configure `CORS_ORIGINS` explicitly with trusted production domain(s). Wildcards (`*`) are strictly rejected.

2. **Back Up the Database:**
   - Perform a full transactional backup of the production database prior to any schema changes:
     ```bash
     pg_dump -h <host> -U <user> -d <dbname> -F c -b -v -f "backup_$(date +%Y%m%d_%H%M%S).dump"
     ```

3. **Execute Database Migrations:**
   - Apply pending schema revisions as an explicit pre-start deployment step:
     ```bash
     cd backend
     python -m alembic upgrade head
     ```

4. **Verify Migration Results:**
   - Confirm current revision matches expected `head`:
     ```bash
     python -m alembic current
     ```

5. **Start or Restart Application Services:**
   - Launch application workers using Uvicorn/Gunicorn:
     ```bash
     uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
     ```

6. **Verify Health and Readiness:**
   - Probe the health endpoint:
     ```bash
     curl -i http://localhost:8000/api/v1/health
     ```
   - Confirm HTTP `200 OK` response with `"status": "healthy"` and `"database": "connected"`. If the database is unreachable, the endpoint returns HTTP `503 Service Unavailable`.
   - Check application and container logs for any runtime errors.

---

## Single-System Deployment Model & Cloning for Another Company

Each TrackEdge ERP deployment serves **one ERP system for one customer**. There is no runtime organization switcher or multi-organization selector.

To deploy an independent installation for another company:

1. **Clone the repository** to a new directory or server.
2. **Create a dedicated `.env`** from `.env.example` (development) or `.env.prod.example` (production) with:
   - A unique `SECRET_KEY` (at least 32 characters; e.g., `python -c "import secrets; print(secrets.token_hex(32))"`).
   - A dedicated database in `DATABASE_URL` (e.g., its own PostgreSQL database and role).
   - Company-specific `CORS_ORIGINS`, `TRUSTED_HOSTS`, and `VITE_API_BASE_URL` (and cookie domain if needed).
3. **Run database migrations:**
   ```bash
   cd backend
   python -m alembic upgrade head
   ```
4. **Bootstrap the initial admin of the system** (uses a `TRACKEDGE_ADMIN_PASSWORD` env var or interactive prompt):
   ```bash
   cd backend
   python scripts/bootstrap_admin.py --name "System Admin" --email "admin@company.com"
   ```
   Optional `--system-name "Company ERP"` and `--system-slug "company-erp"` flags customize the internal singleton system record (`--org-name` / `--org-slug` remain accepted aliases).
5. **Build and start** the backend and frontend (`npm run build` in `frontend/`).

---

## Backing Up and Migrating an Existing Database

Always take and verify a backup before running migrations against an existing database (never run migrations directly against a live database without a verified backup):

```bash
# PostgreSQL backup example
pg_dump -U postgres -d trackedge_crm | gzip > trackedge_crm_backup_$(date -u +%Y%m%dT%H%M%SZ).sql.gz
gzip -t trackedge_crm_backup_*.sql.gz
```

Then apply the migration:

```bash
cd backend
python -m alembic upgrade head
```

- **Single-organization databases:** Revision `c4d5e6f7a8b9` (`enforce_single_system_installation`) enforces at most one internal `organizations` row (`singleton_key = 1`) while preserving all existing users, roles, leads, ownership, `lead_access` grants, activities, comments, services, avatars, and the default system icon (`organizations.icon_url`).
- **Multi-organization databases:** If `c4d5e6f7a8b9` detects more than one row in `organizations`, it **aborts safely before making any schema or data changes** and lists the detected organizations. You must decide whether to split each organization into its own separate database/deployment or consolidate into one organization before re-running `alembic upgrade head`.

---

## Preservation of Reference Assets

The files in `Draft/` are strictly preserved design references:
* `Draft/Ages Edu ERP.pptx`: Visual workflows, screen designs, status counts, and operational patterns.
* `Draft/ages_edu_erp (1).jsx`: Reference implementation of the 3-column ERP operational layout and student data model.
