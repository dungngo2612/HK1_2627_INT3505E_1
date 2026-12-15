def test_pricing_returns_three_tiers(client):
    response = client.get("/api/v1/pricing")

    assert response.status_code == 200
    assert response.json["tiers"] == {
        "free": [10_000, 0.50],
        "pro": [1_000_000, 0.30],
        "ent": [None, 0.10],
    }
    assert response.headers["Cache-Control"] == "public, max-age=60"


def test_pricing_version_matches_body(client):
    response = client.get("/api/v1/pricing")

    assert response.headers["X-Pricing-Version"] == response.json["v"] == "2026-08-31"


def test_usage_calculates_overage_without_caching(app, client):
    path = "/api/v1/usage/c1"
    response = client.get(path)
    assert response.status_code == 200
    assert response.json["cost_usd"] == 0.0
    assert response.headers["Cache-Control"] == "no-store"

    runner = app.test_cli_runner()
    assert runner.invoke(args=["set-usage", "c1", "12000"]).exit_code == 0
    response = client.get(path + "?tier=free")
    assert response.json == {"cid": "c1", "calls": 12_000, "cost_usd": 1.0, "v": "2026-08-31"}
    assert response.headers["X-Pricing-Version"] == response.json["v"]

    assert runner.invoke(args=["set-usage", "c1", "1000500"]).exit_code == 0
    assert client.get(path + "?tier=pro").json["cost_usd"] == 0.15
    assert client.get(path + "?tier=ent").json["cost_usd"] == 0.0
    invalid = client.get(path + "?tier=invalid")
    assert invalid.status_code == 400
    assert invalid.json["error"]["code"] == "invalid_tier"
    assert invalid.headers["Cache-Control"] == "no-store"
