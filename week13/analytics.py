import re
import time
from datetime import datetime, timedelta, timezone

from flask import g, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import distinct, func, select
from sqlalchemy.exc import SQLAlchemyError


db = SQLAlchemy()
CUSTOMER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
INTERNAL_PATHS = ("/admin", "/health", "/api/v1/admin", "/api/v1/health")


class ApiEvent(db.Model):
    __tablename__ = "api_events"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.String(64), index=True)
    endpoint = db.Column(db.String(128), nullable=False)
    status = db.Column(db.Integer, nullable=False)
    latency_ms = db.Column(db.Float, nullable=False)
    occurred_at = db.Column(db.DateTime, nullable=False, index=True)


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def install_analytics(app):
    @app.before_request
    def start_timer():
        g.request_started = time.perf_counter()

    @app.after_request
    def log_event(response):
        if any(request.path == path or request.path.startswith(path + "/") for path in INTERNAL_PATHS):
            return response

        customer_id = request.headers.get("X-Customer-Id", "")
        try:
            db.session.add(ApiEvent(
                customer_id=customer_id if CUSTOMER_ID.fullmatch(customer_id) else None,
                endpoint=request.endpoint or "unknown",
                status=response.status_code,
                latency_ms=(time.perf_counter() - g.request_started) * 1000,
                occurred_at=utc_now(),
            ))
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception("Could not save API event")
        return response

    @app.get("/api/v1/admin/metrics")
    def metrics():
        now = utc_now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_calls = db.session.scalar(
            select(func.count(ApiEvent.id)).where(ApiEvent.occurred_at.between(midnight, now))
        )
        api_mau = db.session.scalar(
            select(func.count(distinct(ApiEvent.customer_id))).where(
                ApiEvent.occurred_at.between(now - timedelta(days=30), now)
            )
        )
        return {"today_calls": today_calls, "api_mau_30d": api_mau}
