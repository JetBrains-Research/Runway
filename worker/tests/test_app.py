from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from executor.app import app


def test_health_check():
    mock_service = MagicMock()
    mock_service.start = AsyncMock()
    mock_service.stop = AsyncMock()

    with (
        patch("executor.app.NatsService", return_value=mock_service),
        patch("executor.app.shutdown_process_pool"),
    ):
        with TestClient(app) as client:
            response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
