import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastapi_idempotency_key import IdempotencyMiddleware, MemoryIdempotencyStore


call_count = 0


def build_app(**middleware_kwargs):
    global call_count
    call_count = 0

    app = FastAPI()

    @app.post("/orders")
    def create_order(body: dict):
        global call_count
        call_count += 1
        return {"id": "order-123", "call": call_count}

    @app.patch("/orders/{order_id}")
    def update_order(order_id: str, body: dict):
        global call_count
        call_count += 1
        return {"id": order_id, "call": call_count}

    @app.get("/orders")
    def list_orders():
        global call_count
        call_count += 1
        return []

    store = MemoryIdempotencyStore()
    app.add_middleware(IdempotencyMiddleware, store=store, **middleware_kwargs)
    return app, store


def test_first_request_is_handled_normally():
    app, _ = build_app()
    client = TestClient(app)
    resp = client.post("/orders", json={"item": "book"}, headers={"Idempotency-Key": "key-1"})
    assert resp.status_code == 200
    assert resp.json()["call"] == 1


def test_duplicate_key_returns_cached_response_without_executing_handler():
    app, _ = build_app()
    client = TestClient(app)
    r1 = client.post("/orders", json={"item": "book"}, headers={"Idempotency-Key": "key-abc"})
    r2 = client.post("/orders", json={"item": "book"}, headers={"Idempotency-Key": "key-abc"})
    assert r1.json() == {"id": "order-123", "call": 1}
    assert r2.json() == {"id": "order-123", "call": 1}  # handler NOT called again
    assert call_count == 1


def test_duplicate_response_has_idempotency_replayed_header():
    app, _ = build_app()
    client = TestClient(app)
    client.post("/orders", json={"item": "book"}, headers={"Idempotency-Key": "replay-key"})
    r2 = client.post("/orders", json={"item": "book"}, headers={"Idempotency-Key": "replay-key"})
    assert r2.headers.get("idempotency-replayed") == "true"


def test_different_keys_are_independent():
    app, _ = build_app()
    client = TestClient(app)
    r1 = client.post("/orders", json={"item": "a"}, headers={"Idempotency-Key": "k1"})
    r2 = client.post("/orders", json={"item": "b"}, headers={"Idempotency-Key": "k2"})
    assert r1.json()["call"] == 1
    assert r2.json()["call"] == 2


def test_request_without_key_is_not_cached():
    app, _ = build_app()
    client = TestClient(app)
    client.post("/orders", json={"item": "book"})
    client.post("/orders", json={"item": "book"})
    assert call_count == 2


def test_get_requests_are_not_intercepted():
    app, _ = build_app()
    client = TestClient(app)
    client.get("/orders", headers={"Idempotency-Key": "k-get"})
    client.get("/orders", headers={"Idempotency-Key": "k-get"})
    assert call_count == 2


def test_same_key_different_body_returns_422_when_enforce_match_true():
    app, _ = build_app(enforce_request_match=True)
    client = TestClient(app)
    client.post("/orders", json={"item": "book"},  headers={"Idempotency-Key": "strict-key"})
    resp = client.post("/orders", json={"item": "different"}, headers={"Idempotency-Key": "strict-key"})
    assert resp.status_code == 422


def test_same_key_different_body_allowed_when_enforce_match_false():
    app, _ = build_app(enforce_request_match=False)
    client = TestClient(app)
    client.post("/orders", json={"item": "book"},      headers={"Idempotency-Key": "loose-key"})
    resp = client.post("/orders", json={"item": "other"}, headers={"Idempotency-Key": "loose-key"})
    # Returns cached — no 422
    assert resp.status_code == 200
    assert resp.json()["call"] == 1


def test_idempotency_key_echoed_in_response_header():
    app, _ = build_app()
    client = TestClient(app)
    resp = client.post("/orders", json={}, headers={"Idempotency-Key": "echo-me"})
    assert resp.headers.get("idempotency-key") == "echo-me"


def test_patch_method_is_covered_by_default():
    app, _ = build_app()
    client = TestClient(app)
    r1 = client.patch("/orders/42", json={"status": "shipped"}, headers={"Idempotency-Key": "patch-k"})
    r2 = client.patch("/orders/42", json={"status": "shipped"}, headers={"Idempotency-Key": "patch-k"})
    assert r1.json() == r2.json()
    assert call_count == 1
