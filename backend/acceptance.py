"""Приёмочные проверки запущенного сервиса управления подписками по HTTP."""
import argparse
from uuid import uuid4

import httpx


def request(client, method, path, expected, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == expected, (
        f"{method} {path}: ожидался HTTP {expected}, получен HTTP {response.status_code}"
    )
    assert response.headers["content-type"].startswith("application/json"), (
        f"{method} {path}: ожидался ответ в формате JSON"
    )
    print(f"{method} {path}: получен HTTP {response.status_code}")
    return response.json()


def sign_in(client):
    credentials = {"email": f"acceptance-{uuid4().hex}@example.com", "password": "password123"}
    request(client, "POST", "/auth/register", 201, json=credentials)
    session = request(client, "POST", "/auth/login", 200, json=credentials)
    assert session["token_type"] == "bearer"
    return {"Authorization": f"Bearer {session['access_token']}"}


def run(client):
    print("Сценарий 1. Списания, пауза, возобновление и мягкое удаление")
    weekly = {"title": "Недельная подписка", "amount": 100, "period": "week", "start_date": "2026-01-01"}
    monthly = {**weekly, "title": "Месячная подписка", "amount": 300, "period": "month"}
    owner = sign_in(client)
    assert request(client, "POST", "/subscriptions", 201, headers=owner, json=weekly)["status"] == "active"
    sub = request(client, "POST", "/subscriptions", 201, headers=owner, json=monthly)
    path = f"/subscriptions/{sub['id']}"
    dates = {"date_from": "2026-01-01", "date_to": "2026-01-31"}
    analytics = "/analytics/expenses"
    assert request(client, "GET", analytics, 200, headers=owner, params=dates)["total_expenses"] == 800
    assert request(client, "PATCH", path, 200, headers=owner, json={"status": "paused"})["status"] == "paused"
    assert request(client, "GET", analytics, 200, headers=owner, params=dates)["total_expenses"] == 500
    assert request(client, "PATCH", path, 200, headers=owner, json={"status": "active"})["status"] == "active"
    assert request(client, "GET", analytics, 200, headers=owner, params=dates)["total_expenses"] == 800

    print("Сценарий 2. Изоляция данных пользователей и защита операций")
    other = sign_in(client)
    assert request(client, "GET", "/subscriptions", 200, headers=other) == []
    assert request(client, "GET", analytics, 200, headers=other, params=dates)["total_expenses"] == 0
    request(client, "PATCH", path, 404, headers=other, json={"status": "paused"})
    request(client, "DELETE", path, 404, headers=other)
    assert request(client, "DELETE", path, 200, headers=owner)["status"] == "deleted"
    visible = request(client, "GET", "/subscriptions", 200, headers=owner)
    assert [item["title"] for item in visible] == [weekly["title"]]
    assert request(client, "GET", analytics, 200, headers=owner, params=dates)["total_expenses"] == 500
    request(client, "GET", "/subscriptions", 401)

    print("Сценарий 3. Проверка входных данных и выход из системы")
    request(client, "POST", "/subscriptions", 400, headers=owner, json={**weekly, "period": "day"})
    request(client, "GET", analytics, 400, headers=owner, params={**dates, "date_from": "2026-02-01"})
    request(client, "POST", "/auth/logout", 200, headers=owner)
    assert request(client, "GET", "/auth/me", 401, headers=owner)["detail"] == "Token revoked"
    assert request(client, "GET", "/auth/me", 200, headers=other)["email"].startswith("acceptance-")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, add_help=False, usage=argparse.SUPPRESS
    )
    arguments = parser.add_argument_group("Параметры")
    arguments.add_argument("-h", "--help", action="help", help="Показать справку")
    arguments.add_argument(
        "--url", default="http://127.0.0.1:8000", metavar="АДРЕС",
        help="Адрес запущенного сервера (по умолчанию %(default)s)",
    )
    args = parser.parse_args()
    with httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", timeout=10, trust_env=False) as client:
        run(client)
    print("Пройдены все три приёмочных сценария")
