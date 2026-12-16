# GiaoHẹn API

Theo dõi hạn giao của từng đơn từ trạng thái do shop gửi. Flask lưu đơn, sự kiện và số liệu vào SQLite. Xem [business plan](business-plan.pdf).

```sh
cd week13/homework
python -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
export GIAOHEN_API_KEYS='{"shop-demo":"demo-shop-key"}'
export GIAOHEN_ADMIN_KEY=demo-admin-key
python -m flask --app giaohen run --port 5000
```

Trong terminal thứ hai, tạo đơn rồi đọc lại bằng URI trong header `Location`.

```sh
API=http://127.0.0.1:5000/api/v1
curl -i "$API/shipments" -H 'X-API-Key: demo-shop-key' \
  -H 'Content-Type: application/json' \
  -d '{"order_ref":"SO-42","carrier":"ghn","promised_at":"2099-01-01T09:00:00+07:00"}'
curl -s "$API/shipments?limit=10" -H 'X-API-Key: demo-shop-key'
curl -s "$API/admin/metrics" -H 'X-API-Key: demo-admin-key'
```

Lần tạo đơn đầu trả `201`, `X-RateLimit-Remaining: 59` và một JSON có dạng sau. `id` và `created_at` thay đổi theo lần tạo.

```json
{"id":"<id>","order_ref":"SO-42","carrier":"ghn","promised_at":"2099-01-01T02:00:00Z",
 "created_at":"<UTC>","status":"pending","last_event_at":null,"sla_status":"pending"}
```

`GET /shipments/<id>` đọc một đơn. `POST /shipments/<id>/events` nhận `event_ref`, `status` (`in_transit`, `out_for_delivery`, `delivered` hoặc `failed`) và `occurred_at` theo RFC 3339, có giây và múi giờ. Gửi lại cùng sự kiện trả `200`. Dữ liệu khác cùng `event_ref` trả `409`.

Key sai trả `401`. Giới hạn dùng chung giữa các endpoint của mỗi shop là 60 request/phút, sau đó trả `429`. Admin metrics dùng key riêng và trả `today_calls`, `today_5xx`, `api_mau_30d`. Thay `order_ref` khi chạy lại ví dụ tạo đơn.

Chạy kiểm thử từ `week13/homework` bằng `python -m pytest -q`.
