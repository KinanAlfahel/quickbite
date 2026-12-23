"""Unit tests for the Order API. Service Bus is replaced by a fake, so no Docker is needed."""

import json

import main
import pytest
from azure.servicebus.exceptions import MessagingEntityNotFoundError
from fastapi.testclient import TestClient

# ---------- Fake Service Bus ----------


class FakeSender:
    def __init__(self, bus, topic_name):
        self.bus = bus
        self.topic_name = topic_name

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_messages(self, message):
        if self.bus.down:
            raise ConnectionError("Service Bus is down")
        if self.topic_name not in self.bus.topics:
                        raise MessagingEntityNotFoundError(message=f"Topic '{self.topic_name}' not found")
        self.bus.sent.append((self.topic_name, message))


class FakeServiceBusClient:
    """Behaves like Service Bus: only topics in `topics` exist."""

    def __init__(self, topics=("pizza-palace", "burger-barn", "sushi-spot"), down=False):
        self.topics = set(topics)
        self.down = down
        self.sent = []  # list of (topic_name, message)

    def get_topic_sender(self, topic_name):
        return FakeSender(self, topic_name)


@pytest.fixture
def bus(monkeypatch):
    fake = FakeServiceBusClient()
    monkeypatch.setattr(main, "servicebus_client", fake)
    return fake


@pytest.fixture
def client():
    # Not "with TestClient(...)": that would start the real Service Bus client
    return TestClient(main.app)


VALID_ORDER = {
    "restaurant": "pizza-palace",
    "customer_name": "Sara",
    "delivery_address": "Olaya Street, Riyadh",
    "items": [{"name": "Margherita", "quantity": 2}],
}

# ---------- Tests ----------


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_order_is_published_to_the_restaurant_topic(client, bus):
    response = client.post("/orders", json=VALID_ORDER)

    assert response.status_code == 202
    order = response.json()
    assert order["status"] == "placed"
    assert order["order_id"]
    assert order["created_at"]

    assert len(bus.sent) == 1
    topic_name, message = bus.sent[0]
    assert topic_name == "pizza-palace"
    assert message.message_id == order["order_id"]
    assert message.subject == "OrderPlaced"
    assert message.content_type == "application/json"

    body = json.loads(str(message))
    assert body["order_id"] == order["order_id"]
    assert body["items"] == VALID_ORDER["items"]


def test_new_restaurant_works_once_its_topic_exists(client, bus):
    bus.topics.add("shawarma-house")  # e.g. added from the Management screen + restart
    response = client.post("/orders", json={**VALID_ORDER, "restaurant": "shawarma-house"})
    assert response.status_code == 202
    assert bus.sent[0][0] == "shawarma-house"


def test_unknown_restaurant_returns_404(client, bus):
    response = client.post("/orders", json={**VALID_ORDER, "restaurant": "taco-town"})
    assert response.status_code == 404
    assert "taco-town" in response.json()["detail"]
    assert bus.sent == []


@pytest.mark.parametrize("bad_id", ["Taco Town", "ab", "pizza_palace", "PIZZA"])
def test_invalid_restaurant_id_is_rejected(client, bus, bad_id):
    response = client.post("/orders", json={**VALID_ORDER, "restaurant": bad_id})
    assert response.status_code == 422
    assert bus.sent == []


def test_order_without_items_is_rejected(client, bus):
    response = client.post("/orders", json={**VALID_ORDER, "items": []})
    assert response.status_code == 422
    assert bus.sent == []


def test_quantity_above_20_is_rejected(client, bus):
    response = client.post("/orders", json={**VALID_ORDER, "items": [{"name": "Margherita", "quantity": 21}]})
    assert response.status_code == 422


def test_empty_customer_name_is_rejected(client, bus):
    response = client.post("/orders", json={**VALID_ORDER, "customer_name": ""})
    assert response.status_code == 422


def test_service_bus_down_returns_503(client, monkeypatch):
    monkeypatch.setattr(main, "servicebus_client", FakeServiceBusClient(down=True))
    response = client.post("/orders", json=VALID_ORDER)
    assert response.status_code == 503




# ---------- Notifications (written by the Event Grid subscriber) ----------


class FakeNotifications:
    def __init__(self, items):
        self.items = items
        self.partitions_read = []

    def query_items(self, query, parameters, partition_key):
        self.partitions_read.append(partition_key)
        order_id = parameters[0]["value"]
        return [item for item in self.items if item["order_id"] == order_id]


def test_order_notifications_are_returned_oldest_first(client, monkeypatch):
    fake = FakeNotifications([
        {"order_id": "o1", "type": "OrderDelivered", "message": "Delivered", "created_at": "2026-12-23T10:30:00+00:00"},
        {"order_id": "o1", "type": "OrderAccepted", "message": "Accepted", "created_at": "2026-12-23T10:05:00+00:00"},
        {"order_id": "o2", "type": "OrderAccepted", "message": "Another order", "created_at": "2026-12-23T10:00:00+00:00"},
    ])
    monkeypatch.setattr(main, "notifications_container", fake)

    response = client.get("/orders/o1/notifications")

    assert response.status_code == 200
    assert [n["message"] for n in response.json()] == ["Accepted", "Delivered"]
    assert fake.partitions_read == ["o1"]  # reads one partition only


def test_order_without_notifications_returns_empty_list(client, monkeypatch):
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([]))
    assert client.get("/orders/unknown-order/notifications").json() == []
