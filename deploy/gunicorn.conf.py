"""Gunicorn production configuration for TrackEdge CRM (Ubuntu + Nginx Unix socket)."""

# Dedicated Unix socket matching VPS layout (/opt/<app>/run/<app>.sock)
bind = "unix:/opt/trackedge-crm/run/trackedge-crm.sock"

# 3 ASGI workers matching existing VPS services (exam-portal / aiqm-spc) on KVM 2
workers = 3
worker_class = "uvicorn.workers.UvicornWorker"

# Allow Nginx (local reverse proxy over chmod 660 Unix socket) to forward X-Forwarded-* headers
forwarded_allow_ips = "*"

# Restrict socket permissions to owner (trackedge) and Nginx group (www-data)
umask = 0o007

# Graceful worker lifecycle
timeout = 60
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100

# Journald-friendly logging
accesslog = "-"
errorlog = "-"
loglevel = "info"
