import sqlite3
from datetime import timedelta
from time import perf_counter

from flask import g, request

from .storage import get_db, timestamp, utc_now


def install_analytics(app):
    @app.before_request
    def start_timer():
        g.started_at = perf_counter()

    @app.after_request
    def record_event(response):
        if request.endpoint == "admin_metrics":
            response.cache_control.no_store = True
        if request.path != "/api/v1/shipments" and not request.path.startswith("/api/v1/shipments/"):
            return response

        response.cache_control.no_store = True
        try:
            db = get_db()
            with db:
                db.execute(
                    """INSERT INTO api_events (tenant_id, route, status, latency_ms, occurred_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (g.get("tenant_id"), request.url_rule.rule if request.url_rule else "unmatched",
                     response.status_code, (perf_counter() - g.started_at) * 1000, timestamp(utc_now())),
                )
        except sqlite3.Error:
            app.logger.exception("Could not record API event")
        return response

    @app.get("/api/v1/admin/metrics")
    def admin_metrics():
        now = utc_now()
        utc_midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today = get_db().execute(
            """SELECT COUNT(*) AS today_calls,
                      COUNT(CASE WHEN status BETWEEN 500 AND 599 THEN 1 END) AS today_5xx
               FROM api_events WHERE occurred_at BETWEEN ? AND ?""",
            (timestamp(utc_midnight), timestamp(now)),
        ).fetchone()
        mau = get_db().execute(
            """SELECT COUNT(DISTINCT tenant_id) FROM api_events
               WHERE occurred_at BETWEEN ? AND ? AND status BETWEEN 200 AND 299""",
            (timestamp(now - timedelta(days=30)), timestamp(now)),
        ).fetchone()[0]
        return {**dict(today), "api_mau_30d": mau}
