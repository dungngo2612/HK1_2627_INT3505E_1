import time
from typing import TypedDict
from urllib.parse import quote

import requests


class Pricing(TypedDict):
    v: str
    tiers: dict[str, list]


class Usage(TypedDict):
    cid: str
    calls: int
    cost_usd: float
    v: str


class APIError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(f"{status} {code}: {message}")
        self.code = code
        self.message = message
        self.status = status


class UetShopClient:
    def __init__(
        self,
        api_key: str,
        base: str = "http://localhost:5000",
        retries: int = 3,
        timeout: float = 10,
    ):
        if not api_key.startswith(("sk_test_", "sk_live_")):
            raise ValueError("API key must start with sk_test_ or sk_live_.")
        if retries < 1:
            raise ValueError("retries must be at least 1.")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {api_key}"
        self.base = base.rstrip("/")
        self.retries = retries
        self.timeout = timeout

    def pricing(self) -> Pricing:
        return self._get("/api/v1/pricing")

    def usage(self, customer_id: str, tier: str = "free") -> Usage:
        path = f"/api/v1/usage/{quote(customer_id, safe='')}"
        return self._get(path, params={"tier": tier})

    def _get(self, path: str, **kwargs):
        for attempt in range(self.retries):
            response = self.session.get(f"{self.base}{path}", timeout=self.timeout, **kwargs)
            status = response.status_code
            if status == 429 or 500 <= status < 600:
                if attempt + 1 == self.retries:
                    raise APIError("max_retries", "Retry attempts exhausted.", status)
                time.sleep(2**attempt)
                continue
            if response.ok:
                return response.json()

            try:
                payload = response.json()
            except ValueError:
                payload = None
            error = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error, dict):
                raise APIError(error.get("code", "http_error"), error.get("message", "Request failed."), status)
            raise APIError("http_error", response.reason or "Request failed.", status)
