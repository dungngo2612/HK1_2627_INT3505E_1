from hmac import compare_digest
from pathlib import Path

from flask import Flask, abort, g, request
from flask_limiter import Limiter
from werkzeug.exceptions import HTTPException

from .analytics import install_analytics
from .shipments import shipment_routes
from .storage import init_db


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "giaohen.sqlite3"),
        API_KEYS={},
        ADMIN_KEY="",
        RATE_LIMIT="60 per minute",
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    app.config.from_prefixed_env(prefix="GIAOHEN")
    if config is not None:
        app.config.update(config)

    merchant_keys = app.config["API_KEYS"]
    admin_key = app.config["ADMIN_KEY"]
    if not isinstance(merchant_keys, dict) or not merchant_keys or any(
        not isinstance(value, str) or not value for value in merchant_keys.values()
    ):
        raise ValueError("GIAOHEN_API_KEYS must map shop IDs to non-empty keys.")
    if not isinstance(admin_key, str) or not admin_key or admin_key in merchant_keys.values():
        raise ValueError("Set a separate GIAOHEN_ADMIN_KEY.")
    if len(set(merchant_keys.values())) != len(merchant_keys):
        raise ValueError("Each shop needs a unique API key.")

    init_db(app)
    install_analytics(app)
    app.register_blueprint(shipment_routes)

    @app.before_request
    def authenticate():
        supplied = request.headers.get("X-API-Key", "").encode()
        if request.endpoint == "admin_metrics":
            if not compare_digest(supplied, admin_key.encode()):
                abort(401, description="A valid admin key is required.")
        elif request.blueprint == shipment_routes.name:
            for tenant, key in merchant_keys.items():
                if compare_digest(supplied, key.encode()):
                    g.tenant_id = tenant
                    return
            abort(401, description="A valid shop key is required.")

    limiter = Limiter(
        key_func=lambda: g.tenant_id,
        application_limits=[app.config["RATE_LIMIT"]],
        headers_enabled=True,
        storage_uri="memory://",
        retry_after="delta-seconds",
    )

    @limiter.request_filter
    def skip_non_shipment_routes():
        return request.blueprint != shipment_routes.name

    limiter.init_app(app)

    @app.errorhandler(HTTPException)
    def json_error(error):
        response = error.get_response()
        response.set_data(app.json.dumps({
            "error": {"code": error.name.lower().replace(" ", "_"), "message": error.description}
        }))
        response.content_type = "application/json"
        return response

    return app
