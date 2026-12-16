import re
from datetime import datetime
from uuid import uuid4

from flask import Blueprint, abort, g, jsonify, request, url_for

from .storage import SHIPMENTS_WITH_LATEST_EVENT, get_db, timestamp, utc_now


shipment_routes = Blueprint("shipments", __name__, url_prefix="/api/v1/shipments")
REFERENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
EVENT_STATUSES = ("in_transit", "out_for_delivery", "delivered", "failed")


def json_fields(*fields):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.keys() != set(fields):
        abort(400, description=f"Provide exactly these JSON fields: {', '.join(fields)}.")
    return data


def reference(data, field):
    value = data[field]
    if not isinstance(value, str) or not REFERENCE.fullmatch(value):
        abort(400, description=f"{field} must be an opaque identifier of 1 to 64 letters, digits, _ or -.")
    return value


def parse_timestamp(data, field):
    value = data[field]
    if isinstance(value, str) and RFC3339.fullmatch(value):
        try:
            return timestamp(datetime.fromisoformat(value.replace("Z", "+00:00")))
        except (ValueError, OverflowError):
            pass
    abort(400, description=f"{field} must be an RFC 3339 timestamp with seconds and a timezone.")


def shipment_view(row, now):
    shipment = dict(row)
    status = shipment.pop("event_status") or "pending"
    shipment["status"] = status
    if status == "delivered":
        shipment["sla_status"] = "on_time" if shipment["last_event_at"] <= shipment["promised_at"] else "late"
    else:
        shipment["sla_status"] = "late" if now > shipment["promised_at"] else "pending"
    return shipment


def owned_shipment(shipment_id):
    row = get_db().execute(
        SHIPMENTS_WITH_LATEST_EVENT + " WHERE s.tenant_id = ? AND s.id = ?",
        (g.tenant_id, shipment_id),
    ).fetchone()
    if row is None:
        abort(404, description="Shipment not found.")
    return row


@shipment_routes.post("")
def create_shipment():
    data = json_fields("order_ref", "carrier", "promised_at")
    order_ref = reference(data, "order_ref")
    carrier = reference(data, "carrier")
    promised_at = parse_timestamp(data, "promised_at")
    shipment_id = uuid4().hex
    now = timestamp(utc_now())
    db = get_db()
    with db:
        cursor = db.execute(
            """INSERT INTO shipments (id, tenant_id, order_ref, carrier, promised_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (tenant_id, order_ref) DO NOTHING""",
            (shipment_id, g.tenant_id, order_ref, carrier, promised_at, now),
        )
    if cursor.rowcount == 0:
        abort(409, description="A shipment already exists for this order_ref.")
    location = url_for("shipments.get_shipment", shipment_id=shipment_id)
    return jsonify(shipment_view(owned_shipment(shipment_id), now)), 201, {"Location": location}


@shipment_routes.get("")
def list_shipments():
    try:
        limit = int(request.args.get("limit", "50"))
        offset = int(request.args.get("offset", "0"))
    except ValueError:
        abort(400, description="limit and offset must be integers.")
    if not 1 <= limit <= 100 or not 0 <= offset < 2**63:
        abort(400, description="limit must be 1–100 and offset must be a non-negative SQLite integer.")

    rows = get_db().execute(
        SHIPMENTS_WITH_LATEST_EVENT + """
        WHERE s.tenant_id = ? ORDER BY s.created_at DESC, s.id DESC LIMIT ? OFFSET ?
        """,
        (g.tenant_id, limit + 1, offset),
    ).fetchall()
    now = timestamp(utc_now())
    return {
        "items": [shipment_view(row, now) for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@shipment_routes.get("/<shipment_id>")
def get_shipment(shipment_id):
    return shipment_view(owned_shipment(shipment_id), timestamp(utc_now()))


@shipment_routes.post("/<shipment_id>/events")
def add_event(shipment_id):
    owned_shipment(shipment_id)
    data = json_fields("event_ref", "status", "occurred_at")
    event_ref = reference(data, "event_ref")
    status = data["status"]
    occurred_at = parse_timestamp(data, "occurred_at")
    now = timestamp(utc_now())
    if status not in EVENT_STATUSES or occurred_at > now:
        abort(400, description="Provide a valid event status and a timestamp at or before the current time.")

    db = get_db()
    with db:
        cursor = db.execute(
            """INSERT INTO shipment_events (shipment_id, event_ref, status, occurred_at)
               VALUES (?, ?, ?, ?) ON CONFLICT (shipment_id, event_ref) DO NOTHING""",
            (shipment_id, event_ref, status, occurred_at),
        )
        if cursor.rowcount == 0:
            existing = db.execute(
                "SELECT status, occurred_at FROM shipment_events WHERE shipment_id = ? AND event_ref = ?",
                (shipment_id, event_ref),
            ).fetchone()
            if tuple(existing) != (status, occurred_at):
                abort(409, description="event_ref was already used for a different event.")

    return shipment_view(owned_shipment(shipment_id), now), 201 if cursor.rowcount else 200
