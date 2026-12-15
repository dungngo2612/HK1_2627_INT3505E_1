from decimal import Decimal

import click
from flask import Flask, jsonify, request

from analytics import CUSTOMER_ID, db, install_analytics


# Bump the version whenever a quota or overage rate changes.
PRICING_VERSION = "2026-08-31"
TIERS = {
    "free": (10_000, Decimal("0.50")),
    "pro": (1_000_000, Decimal("0.30")),
    "ent": (None, Decimal("0.10")),
}


class CustomerUsage(db.Model):
    customer_id = db.Column(db.String(64), primary_key=True)
    calls = db.Column(db.Integer, nullable=False)


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(SQLALCHEMY_DATABASE_URI="sqlite:///uetshop.db")
    if config is not None:
        app.config.update(config)

    db.init_app(app)
    install_analytics(app)
    with app.app_context():
        db.create_all()

    @app.get("/api/v1/pricing")
    def pricing():
        tiers = {name: [quota, float(rate)] for name, (quota, rate) in TIERS.items()}
        return jsonify(v=PRICING_VERSION, tiers=tiers), {
            "X-Pricing-Version": PRICING_VERSION,
            "Cache-Control": "public, max-age=60",
        }

    @app.get("/api/v1/usage/<cid>")
    def usage(cid):
        headers = {"X-Pricing-Version": PRICING_VERSION, "Cache-Control": "no-store"}
        tier = request.args.get("tier", "free")
        if tier not in TIERS:
            error = {"code": "invalid_tier", "message": "Tier must be free, pro or ent."}
            return jsonify(error=error), 400, headers

        snapshot = db.session.get(CustomerUsage, cid)
        calls = snapshot.calls if snapshot is not None else 0
        quota, rate = TIERS[tier]
        billable = 0 if quota is None else max(0, calls - quota)
        cost = (billable * rate / 1000).quantize(Decimal("0.0001"))
        return jsonify(cid=cid, calls=calls, cost_usd=float(cost), v=PRICING_VERSION), headers

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.cli.command("set-usage")
    @click.argument("cid")
    @click.argument("calls", type=click.IntRange(min=0))
    def set_usage(cid, calls):
        """Set a customer's call count for the current billing period."""
        if not CUSTOMER_ID.fullmatch(cid):
            raise click.BadParameter("expected 1–64 letters, digits, underscores or hyphens", param_hint="cid")
        db.session.merge(CustomerUsage(customer_id=cid, calls=calls))
        db.session.commit()

    return app
