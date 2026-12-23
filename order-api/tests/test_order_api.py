"""Unit tests for the Order API. Service Bus is replaced by a fake, so no Docker is needed."""

import json
from datetime import datetime, timedelta, timezone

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



# ---------- My orders (per customer) ----------


class FakeOrders:
    def __init__(self, items):
        self.items = items
        self.cross_partition = None

    def query_items(self, query, parameters, enable_cross_partition_query=False):
        self.cross_partition = enable_cross_partition_query
        name = parameters[0]["value"]
        return [o for o in self.items if o["customer_name"] == name]


def minutes_ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def make_customer_order(order_id, customer, created_min_ago, status="placed", driver=None):
    order = {
        "order_id": order_id,
        "restaurant": "pizza-palace",
        "customer_name": customer,
        "items": [{"name": "Margherita", "quantity": 1}],
        "status": status,
        "created_at": minutes_ago(created_min_ago),
    }
    if driver:
        order["driver_id"] = driver
    return order


def test_customer_sees_only_their_own_orders_newest_first(client, monkeypatch):
    orders = FakeOrders([
        make_customer_order("s1", "Sara", 30),
        make_customer_order("s2", "Sara", 5, status="accepted", driver="sami"),
        make_customer_order("k1", "Khalid", 1),
    ])
    monkeypatch.setattr(main, "orders_container", orders)
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([
        {"order_id": "s2", "type": "OrderAccepted", "message": "Accepted by sami", "created_at": minutes_ago(4)},
    ]))

    response = client.get("/customers/Sara/orders")

    assert response.status_code == 200
    result = response.json()
    assert [o["order_id"] for o in result] == ["s2", "s1"]  # only Sara's, newest first
    assert result[0]["status"] == "accepted"
    assert result[0]["driver_id"] == "sami"
    assert [n["message"] for n in result[0]["notifications"]] == ["Accepted by sami"]
    assert result[1]["status"] == "waiting"
    assert result[1]["notifications"] == []
    assert orders.cross_partition is True  # orders are partitioned by restaurant


def test_old_unaccepted_order_shows_as_expired(client, monkeypatch):
    monkeypatch.setattr(main, "orders_container", FakeOrders([make_customer_order("s1", "Sara", 120)]))
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([]))
    assert client.get("/customers/Sara/orders").json()[0]["status"] == "expired"


def test_customer_without_orders_gets_empty_list(client, monkeypatch):
    monkeypatch.setattr(main, "orders_container", FakeOrders([]))
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([]))
    assert client.get("/customers/Nobody/orders").json() == []



def test_cancelled_order_shows_as_cancelled(client, monkeypatch):
    monkeypatch.setattr(main, "orders_container", FakeOrders([make_customer_order("s1", "Sara", 120, status="cancelled")]))
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([]))
    assert client.get("/customers/Sara/orders").json()[0]["status"] == "cancelled"


def test_resubmitted_order_is_waiting_again(client, monkeypatch):
    order = make_customer_order("s1", "Sara", 120)  # would be expired...
    order["resubmitted_at"] = minutes_ago(2)  # ...but it was resubmitted 2 minutes ago
    monkeypatch.setattr(main, "orders_container", FakeOrders([order]))
    monkeypatch.setattr(main, "notifications_container", FakeNotifications([]))
    assert client.get("/customers/Sara/orders").json()[0]["status"] == "waiting"
