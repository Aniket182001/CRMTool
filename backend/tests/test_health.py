import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_root_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        response = await ac.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert "TrackEdge" in data["message"]


@pytest.mark.asyncio
async def test_health_check_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        response = await ac.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "TrackEdge"
    assert data["database"] == "connected"


@pytest.mark.asyncio
async def test_health_check_database_failure_returns_503_and_does_not_leak_details():
    from app.core.database import get_db
    from unittest.mock import AsyncMock

    mock_db = AsyncMock()
    mock_db.execute.side_effect = Exception("FATAL: password authentication failed for user 'secret_admin_user'")

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            response = await ac.get("/api/v1/health")
        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "unavailable"
        assert data["database"] == "unreachable"
        assert data["service"] == "TrackEdge"
        # Confirm sensitive exception details are not exposed in the response
        assert "secret_admin_user" not in response.text
        assert "password authentication failed" not in response.text
    finally:
        app.dependency_overrides.pop(get_db, None)
