# fastapi-idempotency-key

[![PyPI](https://img.shields.io/pypi/v/fastapi-idempotency-key)](https://pypi.org/project/fastapi-idempotency-key/)
[![license](https://img.shields.io/pypi/l/fastapi-idempotency-key)](LICENSE)

> Stripe-style `Idempotency-Key` middleware for FastAPI. Makes any POST or PATCH endpoint safe to retry — the handler runs exactly once per key, and duplicate requests get the cached response.

---

## The problem this solves

Payment endpoints, order creation, anything with real-world side effects — these cannot be safely retried if the client doesn't know whether the first request succeeded. The standard solution (used by Stripe, Adyen, Braintree) is an `Idempotency-Key` header:

- Client generates a unique key per logical operation (UUID)
- Server executes on first request and caches the response
- Identical subsequent requests return the cached response — handler never runs twice
- A different request body on the same key returns `422` (prevents accidental reuse)

---

## Installation

```bash
pip install fastapi-idempotency-key
```

---

## Quick start

```python
from fastapi import FastAPI
from fastapi_idempotency_key import IdempotencyMiddleware, MemoryIdempotencyStore

app = FastAPI()

app.add_middleware(
    IdempotencyMiddleware,
    store=MemoryIdempotencyStore(),
    ttl_seconds=86400,  # cache responses for 24 hours
)

@app.post("/payments")
def charge(body: ChargeRequest):
    # Called at most once per Idempotency-Key, no matter how many retries
    return payment_gateway.charge(body.amount, body.card_token)
```

Client usage:

```http
POST /payments
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000
Content-Type: application/json

{"amount": 9900, "card_token": "tok_visa"}
```

Replayed response (second request with same key):

```http
HTTP/1.1 200 OK
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000
Idempotency-Replayed: true
```

---

## Configuration

| Parameter | Type | Default | Description |
|---|---|---|---|
| `store` | `IdempotencyStore` | `MemoryIdempotencyStore()` | Persistence backend |
| `ttl_seconds` | `int` | `86400` | Response cache TTL |
| `methods` | `list[str]` | `["POST", "PATCH"]` | Methods to intercept |
| `enforce_request_match` | `bool` | `True` | Return 422 if same key sent with different body |

---

## Custom store (Redis, Postgres, etc.)

```python
from fastapi_idempotency_key import IdempotencyStore, IdempotencyRecord
from typing import Optional

class RedisIdempotencyStore(IdempotencyStore):
    async def get(self, key: str) -> Optional[IdempotencyRecord]:
        raw = await redis.get(f"idem:{key}")
        return pickle.loads(raw) if raw else None

    async def set(self, record: IdempotencyRecord) -> None:
        ttl = int(record.expires_at - time.time())
        await redis.setex(f"idem:{record.key}", ttl, pickle.dumps(record))
```

---

## Running tests

```bash
pip install -e ".[dev]"
pytest
```

---

## License

[MIT](LICENSE) © Yabs Mullo Ouma
