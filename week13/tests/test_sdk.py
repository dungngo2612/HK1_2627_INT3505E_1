from unittest.mock import Mock, call

import pytest
from requests import Response

from uetshop_sdk import APIError, UetShopClient


def response(status, body):
    result = Response()
    result.status_code = status
    result._content = body.encode()
    return result


@pytest.fixture
def sdk(monkeypatch):
    client = UetShopClient("sk_test_example", base="http://example.test/")
    monkeypatch.setattr(client.session, "get", Mock())
    return client


def test_sdk_wrappers_and_authorization(sdk):
    sdk.session.get.side_effect = [response(200, '{"tiers": {}}'), response(200, '{"calls": 12}')]

    assert sdk.pricing() == {"tiers": {}}
    assert sdk.usage("c 1", tier="pro") == {"calls": 12}
    assert sdk.session.headers["Authorization"] == "Bearer sk_test_example"
    assert sdk.session.get.call_args_list == [
        call("http://example.test/api/v1/pricing", timeout=10),
        call("http://example.test/api/v1/usage/c%201", timeout=10, params={"tier": "pro"}),
    ]


def test_sdk_retries_429_and_503_with_backoff(sdk, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("uetshop_sdk.client.time.sleep", sleep)
    sdk.session.get.side_effect = [response(429, ""), response(503, ""), response(200, '{}')]

    assert sdk.pricing() == {}
    assert sleep.call_args_list == [call(1), call(2)]


def test_sdk_preserves_api_error_and_does_not_retry_400(sdk):
    sdk.session.get.return_value = response(400, '{"error": {"code": "invalid_tier", "message": "Bad tier"}}')

    with pytest.raises(APIError) as error:
        sdk.usage("c1", tier="bad")

    assert (error.value.status, error.value.code, error.value.message) == (400, "invalid_tier", "Bad tier")
    sdk.session.get.assert_called_once()


def test_sdk_stops_after_last_attempt_without_sleeping(sdk, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("uetshop_sdk.client.time.sleep", sleep)
    sdk.session.get.return_value = response(503, "<html>Unavailable</html>")

    with pytest.raises(APIError) as error:
        sdk.pricing()

    assert (error.value.status, error.value.code) == (503, "max_retries")
    assert sdk.session.get.call_count == 3
    assert sleep.call_args_list == [call(1), call(2)]


def test_sdk_handles_non_json_http_error(sdk):
    sdk.session.get.return_value = response(404, "<html>Not found</html>")

    with pytest.raises(APIError) as error:
        sdk.pricing()

    assert (error.value.status, error.value.code) == (404, "http_error")
    sdk.session.get.assert_called_once()


def test_sdk_rejects_bad_key():
    with pytest.raises(ValueError, match="sk_test_"):
        UetShopClient("wrong")
