# TrackEdge - Multi-User CRM

TrackEdge is a multi-user CRM system being developed for AIQM to manage prospective students, leads, follow-ups, and enrollments with strict multi-user authorization and tenant isolation.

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

## Preservation of Reference Assets

The files in `Draft/` are strictly preserved design references:
* `Draft/Ages Edu ERP.pptx`: Visual workflows, screen designs, status counts, and operational patterns.
* `Draft/ages_edu_erp (1).jsx`: Reference implementation of the 3-column CRM operational layout and student data model.
