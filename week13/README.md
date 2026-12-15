# Buổi 13 · API as a Product

Chạy các lệnh sau từ thư mục `week13` với Python 3.9 trở lên.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt .
flask --app app set-usage c1 12000
flask --app app run --port 5000
```

## Lab 1 · Pricing và usage

```sh
curl -i http://localhost:5000/api/v1/pricing
curl -i -H 'X-Customer-Id: c1' 'http://localhost:5000/api/v1/usage/c1?tier=free'
```

`/pricing` trả ba gói Free, Pro và Enterprise, kèm `X-Pricing-Version` và `Cache-Control: public, max-age=60`. Mỗi gói có dạng `[quota, USD trên 1.000 lượt vượt quota]`. Khi thay giá hoặc quota, cập nhật `PRICING_VERSION` trong `app.py`.

`/usage` dùng `Cache-Control: no-store`. Với gói Free, 12.000 lượt vượt quota 2.000 lượt và có phí 1 USD. Enterprise có quota không giới hạn nên phí vượt quota bằng 0. Lệnh `set-usage` nhập số lượt trong kỳ hiện tại vào SQLite. Khách chưa có số liệu nhận `calls: 0`.

```json
{"cid":"c1","calls":12000,"cost_usd":1.0,"v":"2026-08-31"}
```

## Lab 2 · SDK Python

`python -m pip install .` cài gói `uetshop-sdk` từ mã nguồn trong thư mục này.

```python
from uetshop_sdk import UetShopClient

client = UetShopClient("sk_test_example")
print(client.pricing())
print(client.usage("c1", tier="free"))
```

SDK gửi Bearer key và thử tối đa ba lần mặc định khi nhận `429` hoặc `5xx`, với khoảng chờ 1 giây rồi 2 giây. `APIError` cung cấp `status`, `code` và `message`.

## Lab 3 · Analytics

```sh
curl http://localhost:5000/api/v1/admin/metrics
```

Middleware lưu endpoint, mã HTTP, latency và thời điểm vào `instance/uetshop.db`. `today_calls` đếm request từ 00:00 UTC. `api_mau_30d` đếm khách hàng duy nhất qua `X-Customer-Id` trong 30 ngày gần nhất. Lượt ẩn danh chỉ tính vào số request. Middleware bỏ qua các đường dẫn admin và health. Flask app dùng cho thực hành trên máy local.

Chạy kiểm thử bằng `python -m pytest -q`.
