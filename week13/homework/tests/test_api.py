import sqlite3
from datetime import datetime, timezone

import pytest

from giaohen import create_app


SHIPMENTS = "/api/v1/shipments"
METRICS = "/api/v1/admin/metrics"
SHOP = {"X-API-Key": "test-shop-a"}
OTHER_SHOP = {"X-API-Key": "test-shop-b"}
ADMIN = {"X-API-Key": "test-admin"}
SHIPMENT = {"order_ref": "SO-42", "carrier": "ghn", "promised_at": "2026-12-01T12:00:00+07:00"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    now = datetime(2026, 12, 1, 6, tzinfo=timezone.utc)
    monkeypatch.setattr("giaohen.shipments.utc_now", lambda: now)
    monkeypatch.setattr("giaohen.analytics.utc_now", lambda: now)
    return create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "giaohen.sqlite3"),
        "API_KEYS": {"shop-a": SHOP["X-API-Key"], "shop-b": OTHER_SHOP["X-API-Key"]},
        "ADMIN_KEY": ADMIN["X-API-Key"],
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def shipment_location(client):
    response = client.post(SHIPMENTS, headers=SHOP, json=SHIPMENT)
    assert response.status_code == 201
    return response.headers["Location"]


def test_missing_key(client):
    assert client.get(SHIPMENTS).status_code == 401


def test_wrong_key(client):
    response = client.get(SHIPMENTS, headers={"X-API-Key": "wrong"})
    assert response.status_code == 401
    assert response.json["error"]["code"] == "unauthorized"


def test_create_and_get_return_persisted_shipment(client):
    created = client.post(SHIPMENTS, headers=SHOP, json=SHIPMENT)
    assert created.status_code == 201
    assert created.headers["X-RateLimit-Remaining"] == "59"
    assert created.cache_control.no_store
    assert created.json["order_ref"] == "SO-42"
    assert created.json["promised_at"] == "2026-12-01T05:00:00Z"
    assert created.json["sla_status"] == "late"

    found = client.get(created.headers["Location"], headers=SHOP)
    assert found.status_code == 200
    assert found.json == created.json


def test_list_paginates_with_stable_order(client, shipment_location):
    second = client.post(SHIPMENTS, headers=SHOP, json={**SHIPMENT, "order_ref": "SO-43"})
    page = client.get(SHIPMENTS + "?limit=1", headers=SHOP).json
    assert page["next_offset"] == 1
    tail = client.get(SHIPMENTS + "?limit=1&offset=1", headers=SHOP).json
    assert tail["next_offset"] is None
    ids = [page["items"][0]["id"], tail["items"][0]["id"]]
    assert ids == sorted([shipment_location.rsplit("/", 1)[1], second.json["id"]], reverse=True)


def test_other_shop_cannot_read_or_update_shipment(client, shipment_location):
    assert client.get(SHIPMENTS, headers=OTHER_SHOP).json["items"] == []
    assert client.get(shipment_location, headers=OTHER_SHOP).status_code == 404
    assert client.post(shipment_location + "/events", headers=OTHER_SHOP, json={}).status_code == 404
    assert client.post(SHIPMENTS, headers=OTHER_SHOP, json=SHIPMENT).status_code == 201


def test_duplicate_order_ref_conflicts(client, shipment_location):
    assert client.post(SHIPMENTS, headers=SHOP, json=SHIPMENT).status_code == 409


def test_invalid_timestamp_and_limit(client):
    invalid = {**SHIPMENT, "promised_at": "2026-12-01T12:00:00"}
    assert client.post(SHIPMENTS, headers=SHOP, json=invalid).status_code == 400
    assert client.get(SHIPMENTS + "?limit=101", headers=SHOP).status_code == 400


def test_delivery_uses_event_time_and_retries_are_idempotent(client, shipment_location):
    path = shipment_location + "/events"
    delivered = {"event_ref": "event-2", "status": "delivered", "occurred_at": "2026-12-01T05:00:00Z"}
    result = client.post(path, headers=SHOP, json=delivered)
    assert result.status_code == 201
    assert result.json["sla_status"] == "on_time"
    assert client.post(path, headers=SHOP, json=delivered).status_code == 200
    assert client.post(path, headers=SHOP, json={**delivered, "status": "failed"}).status_code == 409

    earlier = {"event_ref": "event-1", "status": "in_transit", "occurred_at": "2026-12-01T04:00:00Z"}
    assert client.post(path, headers=SHOP, json=earlier).json["status"] == "delivered"


def test_rate_limit_is_shared_by_route_per_shop(client):
    for _ in range(59):
        assert client.get(SHIPMENTS, headers=SHOP).status_code == 200
    created = client.post(SHIPMENTS, headers=SHOP, json=SHIPMENT)
    assert created.status_code == 201
    assert created.headers["X-RateLimit-Remaining"] == "0"

    blocked = client.get(created.headers["Location"], headers=SHOP)
    assert blocked.status_code == 429
    assert blocked.headers["X-RateLimit-Remaining"] == "0"
    assert int(blocked.headers["Retry-After"]) >= 0
    assert client.get(SHIPMENTS, headers=OTHER_SHOP).headers["X-RateLimit-Remaining"] == "59"


def test_admin_metrics_are_private_and_persisted(app, client, shipment_location):
    assert client.get(METRICS, headers=SHOP).status_code == 401
    assert client.get(shipment_location, headers=SHOP).status_code == 200
    assert client.get(SHIPMENTS).status_code == 401
    expected = {"today_calls": 3, "today_5xx": 0, "api_mau_30d": 1}
    metrics = client.get(METRICS, headers=ADMIN)
    assert metrics.json == expected
    assert metrics.cache_control.no_store
    assert create_app(app.config).test_client().get(METRICS, headers=ADMIN).json == expected

    with sqlite3.connect(app.config["DATABASE"]) as db:
        events = db.execute("SELECT tenant_id, route, status, latency_ms FROM api_events ORDER BY id").fetchall()
    assert [(tenant, route, status) for tenant, route, status, _ in events] == [
        ("shop-a", SHIPMENTS, 201),
        ("shop-a", SHIPMENTS + "/<shipment_id>", 200),
        (None, SHIPMENTS, 401),
    ]
    assert all(latency >= 0 for _, _, _, latency in events)
