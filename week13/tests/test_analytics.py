from datetime import datetime, timedelta

from sqlalchemy import select

from analytics import ApiEvent, db


def test_middleware_records_endpoint_status_and_latency(app, client):
    client.get("/api/v1/pricing", headers={"X-Customer-Id": "c1"})
    client.get("/missing", headers={"X-Customer-Id": "alice@example.com"})
    client.get("/health")
    client.get("/api/v1/admin/metrics")

    with app.app_context():
        pricing, missing = db.session.scalars(select(ApiEvent).order_by(ApiEvent.id)).all()
        assert (pricing.customer_id, pricing.endpoint, pricing.status) == ("c1", "pricing", 200)
        assert pricing.latency_ms >= 0
        assert pricing.occurred_at is not None
        assert (missing.customer_id, missing.endpoint, missing.status) == (None, "unknown", 404)


def test_metrics_count_utc_day_and_unique_customers_in_rolling_window(app, client, monkeypatch):
    now = datetime(2026, 8, 31, 12)
    monkeypatch.setattr("analytics.utc_now", lambda: now)

    with app.app_context():
        events = [
            ("old", now - timedelta(days=30, seconds=1)),
            ("at_cutoff", now - timedelta(days=30)),
            ("yesterday", now - timedelta(days=1)),
            ("today", now.replace(hour=0)),
        ]
        for customer_id, occurred_at in events:
            db.session.add(ApiEvent(
                customer_id=customer_id,
                endpoint="pricing",
                status=200,
                latency_ms=1,
                occurred_at=occurred_at,
            ))
        db.session.commit()

    client.get("/api/v1/pricing", headers={"X-Customer-Id": "today"})
    client.get("/api/v1/usage/c2")

    for _ in range(2):
        assert client.get("/api/v1/admin/metrics").json == {"today_calls": 3, "api_mau_30d": 3}
