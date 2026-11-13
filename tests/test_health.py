def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "name" in data
    assert data["health"] == "/api/health"
    assert data["docs"] == "/docs"


def test_health_check_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"
    assert data["storage"]["initialized"] is True
    assert data["storage"]["backend"] == "local"
    assert "version" in data
    assert "timestamp" in data

