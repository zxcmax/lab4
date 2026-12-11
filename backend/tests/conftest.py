"""Общие фикстуры тестов: клиент API и авторизованный пользователь."""
import pytest
from fastapi.testclient import TestClient

from app.dependencies import reset_store
from app.main import create_app

TEST_EMAIL = "user@test.com"
TEST_PASSWORD = "password123"


@pytest.fixture()
def client():
    """Клиент API с чистым хранилищем перед каждым тестом."""
    reset_store()
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers(client):
    """Заголовки с Bearer-токеном зарегистрированного и вошедшего пользователя."""
    client.post(
        "/api/v1/auth/register",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
