"""Смоук/интеграционные тесты API через TestClient (RLR-01, NFR-02, NFR-03, FR-06)."""
from datetime import date

from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _register_and_login(client, email=TEST_EMAIL, password=TEST_PASSWORD):
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# --- Auth -------------------------------------------------------------


def test_register_returns_201(client):
    response = client.post(
        "/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"}
    )

    assert response.status_code == 201


def test_register_duplicate_email_returns_400(client):
    payload = {"email": "a@test.com", "password": "password123"}
    client.post("/api/v1/auth/register", json=payload)

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already exists"


def test_register_invalid_email_returns_400(client):
    response = client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "password123"}
    )

    assert response.status_code == 400  # RLR-01: 400 вместо 422


def test_register_short_password_returns_400(client):
    response = client.post(
        "/api/v1/auth/register", json={"email": "a@test.com", "password": "short"}
    )

    assert response.status_code == 400


def test_login_returns_token(client):
    client.post("/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"})

    response = client.post(
        "/api/v1/auth/login", json={"email": "a@test.com", "password": "password123"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) > 20


def test_login_wrong_password_returns_401(client):
    client.post("/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"})

    response = client.post(
        "/api/v1/auth/login", json={"email": "a@test.com", "password": "wrong_password"}
    )

    assert response.status_code == 401


def test_me_returns_current_user(client, auth_headers):
    response = client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["email"] == TEST_EMAIL


def test_me_without_token_returns_401(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_me_with_garbage_token_returns_401(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})

    assert response.status_code == 401


def test_logout_revokes_token(client, auth_headers):
    response = client.post("/api/v1/auth/logout", headers=auth_headers)
    assert response.status_code == 200

    after_logout = client.get("/api/v1/auth/me", headers=auth_headers)

    assert after_logout.status_code == 401  # FR-06: отозванный токен не работает
    assert after_logout.json()["detail"] == "Token revoked"


# --- Subscriptions ------------------------------------------------------


def test_create_subscription_returns_201(client, auth_headers):
    response = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month", "start_date": "2026-01-01"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["period"] == "month"


def test_create_subscription_invalid_period_returns_400(client, auth_headers):
    response = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "day"},
    )

    assert response.status_code == 400
    assert "Invalid period" in response.json()["detail"]


def test_create_subscription_without_token_returns_401(client):
    response = client.post(
        "/api/v1/subscriptions", json={"title": "Netflix", "amount": 10.0, "period": "month"}
    )

    assert response.status_code == 401  # NFR-04


def test_list_subscriptions_only_own(client, auth_headers):
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    )
    other_headers = _register_and_login(client, email="b@test.com")

    own = client.get("/api/v1/subscriptions", headers=auth_headers)
    foreign = client.get("/api/v1/subscriptions", headers=other_headers)

    assert len(own.json()) == 1
    assert foreign.json() == []  # NFR-04: чужие подписки недоступны


def test_patch_subscription_status(client, auth_headers):
    created = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    ).json()

    response = client.patch(
        f"/api/v1/subscriptions/{created['id']}", headers=auth_headers, json={"status": "paused"}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paused"


def test_patch_missing_subscription_returns_404(client, auth_headers):
    response = client.patch(
        "/api/v1/subscriptions/999", headers=auth_headers, json={"status": "paused"}
    )

    assert response.status_code == 404


def test_delete_subscription_is_soft(client, auth_headers):
    created = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    ).json()

    response = client.delete(f"/api/v1/subscriptions/{created['id']}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "deleted"  # FR-04
    visible = client.get("/api/v1/subscriptions", headers=auth_headers)
    assert visible.json() == []


def test_delete_missing_subscription_returns_404(client, auth_headers):
    response = client.delete("/api/v1/subscriptions/999", headers=auth_headers)

    assert response.status_code == 404


# --- Analytics ----------------------------------------------------------


def test_expenses_for_period(client, auth_headers):
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "A", "amount": 100.0, "period": "week", "start_date": "2026-01-01"},
    )
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "B", "amount": 300.0, "period": "month", "start_date": "2026-01-01"},
    )

    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "2026-01-01", "date_to": "2026-01-31"},
    )

    assert response.status_code == 200
    body = response.json()
    # A: списания 1, 8, 15, 22, 29 января = 500; B: списание 1 января = 300
    assert body["total_expenses"] == 800.0


def test_expenses_invalid_range_returns_400(client, auth_headers):
    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "2026-02-01", "date_to": "2026-01-01"},
    )

    assert response.status_code == 400


def test_expenses_without_token_returns_401(client):
    response = client.get(
        "/api/v1/analytics/expenses", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}
    )

    assert response.status_code == 401


def test_expenses_wrong_date_format_returns_400(client, auth_headers):
    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "not-a-date", "date_to": "2026-01-31"},
    )

    assert response.status_code == 400  # RLR-01


def test_swagger_and_openapi_publish_versioned_routes(client):
    swagger = client.get("/docs")
    assert swagger.status_code == 200
    assert "text/html" in swagger.headers["content-type"]

    specification = client.get("/openapi.json")
    assert specification.status_code == 200
    paths = specification.json()["paths"]
    assert paths
    assert all(path.startswith("/api/v1/") for path in paths)
    assert "post" in paths["/api/v1/auth/register"]
    assert "get" in paths["/api/v1/analytics/expenses"]
