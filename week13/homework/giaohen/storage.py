import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    order_ref TEXT NOT NULL,
    carrier TEXT NOT NULL,
    promised_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (tenant_id, order_ref)
);
CREATE INDEX IF NOT EXISTS shipments_by_tenant ON shipments (tenant_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS shipment_events (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(id),
    event_ref TEXT NOT NULL,
    status TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    UNIQUE (shipment_id, event_ref)
);
CREATE INDEX IF NOT EXISTS latest_shipment_event
    ON shipment_events (shipment_id, occurred_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS api_events (
    id INTEGER PRIMARY KEY,
    tenant_id TEXT,
    route TEXT NOT NULL,
    status INTEGER NOT NULL,
    latency_ms REAL NOT NULL,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS api_events_by_time ON api_events (occurred_at);
"""

SHIPMENTS_WITH_LATEST_EVENT = """
SELECT s.id, s.order_ref, s.carrier, s.promised_at, s.created_at,
       e.status AS event_status, e.occurred_at AS last_event_at
FROM shipments s
LEFT JOIN shipment_events e ON e.id = (
    SELECT id FROM shipment_events WHERE shipment_id = s.id
    ORDER BY occurred_at DESC, id DESC LIMIT 1
)
"""


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=5)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def init_db(app):
    @app.teardown_appcontext
    def close_db(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db = get_db()
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
