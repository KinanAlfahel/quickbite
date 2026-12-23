"""Unit tests for the Driver API with a fake Service Bus (peek-lock) and a fake Cosmos DB."""

import json
import uuid

import main
import pytest
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from azure.servicebus.exceptions import MessagingEntityNotFoundError
from fastapi.testclient import TestClient

# ---------- Fake Cosmos DB ----------


class FakeContainer:
    def __init__(self, items=None):
        self.items = {item["id"]: dict(item) for item in (items or [])}
        self.fail_writes = False

    def read_item(self, item, partition_key):
        if item not in self.items:
            raise CosmosResourceNotFoundError(status_code=404, message="Not found")
        return dict(self.items[item])

    def read_all_items(self):
        return [dict(item) for item in self.items.values()]

    def upsert_item(self, body):
        if self.fail_writes:
            raise RuntimeError("Cosmos DB is down")
        self.items[body["id"]] = dict(body)
        return body


# ---------- Fake Service Bus (drivers subscription, peek-lock) ----------


class FakeMessage:
    def __init__(self, order):
        self.body = json.dumps(order)

    def __str__(self):
        return self.body


class FakeReceiver:
    def __init__(self, bus, topic):
        self.bus = bus
        self.topic = topic

    def __enter__(self):
        if self.topic not in self.bus.topics:
                     raise MessagingEntityNotFoundError(message=f"Topic '{self.topic}' not found")
        return self

    def __exit__(self, *args):
        return False

    def peek_messages(self, max_message_count=1):
        return list(self.bus.topics[self.topic][:max_message_count])  # look, don't remove

    def receive_messages(self, max_message_count=1, max_wait_time=None):
        queue = self.bus.topics[self.topic]
        received = queue[:max_message_count]
        del queue[:max_message_count]  # locked: hidden from other drivers
        self.bus.locked.extend(received)
        return received

    def complete_message(self, message):
        self.bus.locked.remove(message)
        self.bus.completed.append(message)  # gone for good

    def abandon_message(self, message):
        self.bus.locked.remove(message)
        self.bus.topics[self.topic].insert(0, message)  # back for other drivers


class FakeServiceBus:
    def __init__(self, live_topics):
        self.topics = {topic: [] for topic in live_topics}
        self.locked = []
        self.completed = []

    def get_subscription_receiver(self, topic_name, subscription_name):
        assert subscription_name == "drivers"
        return FakeReceiver(self, topic_name)

    def publish(self, restaurant, customer="Sara"):
        order = {
            "order_id": str(uuid.uuid4()),
            "restaurant": restaurant,
            "customer_name": customer,
            "delivery_address": "Olaya Street, Riyadh",
            "items": [{"name": "Margherita", "quantity": 1}],
            "status": "placed",
            "created_at": "2026-12-17T10:00:00+00:00",
        }
        self.topics[restaurant].append(FakeMessage(order))
        return order


# ---------- Fixtures ----------


@pytest.fixture
def bus(monkeypatch):
    # shawarma-house exists in Cosmos DB but its topic is NOT live yet (waiting for a restart)
    fake = FakeServiceBus(live_topics=["pizza-palace", "burger-barn"])
    monkeypatch.setattr(main, "servicebus_client", fake)
    return fake


@pytest.fixture
def db(monkeypatch):
    containers = {
        "restaurants": FakeContainer([{"id": "pizza-palace"}, {"id": "burger-barn"}, {"id": "shawarma-house"}]),
        "drivers": FakeContainer(),
        "orders": FakeContainer(),
    }
    monkeypatch.setattr(main, "containers", containers)
    return containers


@pytest.fixture
def client(bus, db):
    return TestClient(main.app)


def add_driver(client, driver_id, restaurants):
    response = client.put(f"/drivers/{driver_id}/restaurants", json={"restaurants": restaurants})
    assert response.status_code == 200
    return response.json()


# ---------- Drivers ----------


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_driver_chooses_restaurants(client, db):
    driver = add_driver(client, "ali", ["pizza-palace", "burger-barn", "pizza-palace"])
    assert driver["restaurants"] == ["burger-barn", "pizza-palace"]  # sorted, no duplicates
    assert db["drivers"].items["ali"]["restaurants"] == ["burger-barn", "pizza-palace"]
    assert client.get("/drivers/ali").json()["restaurants"] == ["burger-barn", "pizza-palace"]


def test_unknown_restaurant_is_rejected(client, db):
    response = client.put("/drivers/ali/restaurants", json={"restaurants": ["taco-town"]})
    assert response.status_code == 422
    assert "taco-town" in response.json()["detail"]
    assert "ali" not in db["drivers"].items


def test_invalid_restaurant_id_is_rejected(client):
    response = client.put("/drivers/ali/restaurants", json={"restaurants": ["Pizza Palace"]})
    assert response.status_code == 422


def test_unknown_driver_returns_404(client):
    assert client.get("/drivers/nobody").status_code == 404
    assert client.get("/drivers/nobody/available-orders").status_code == 404
    assert client.post("/drivers/nobody/accept-next").status_code == 404


# ---------- Peek ----------


def test_available_orders_only_peeks(client, bus):
    add_driver(client, "ali", ["pizza-palace", "burger-barn"])
    bus.publish("pizza-palace", "Sara")
    bus.publish("burger-barn", "Khalid")

    response = client.get("/drivers/ali/available-orders")

    assert response.status_code == 200
    assert {o["customer_name"] for o in response.json()} == {"Sara", "Khalid"}
    assert len(bus.topics["pizza-palace"]) == 1  # still there: peek doesn't remove
    assert len(bus.topics["burger-barn"]) == 1


def test_restaurant_not_live_yet_is_skipped(client, bus):
    add_driver(client, "fahad", ["pizza-palace", "shawarma-house"])
    bus.publish("pizza-palace")

    response = client.get("/drivers/fahad/available-orders")

    assert response.status_code == 200
    assert len(response.json()) == 1


# ---------- Accept (competing consumers) ----------


def test_accept_next_saves_order_and_completes_message(client, bus, db):
    add_driver(client, "ali", ["pizza-palace"])
    order = bus.publish("pizza-palace")

    response = client.post("/drivers/ali/accept-next")

    assert response.status_code == 200
    accepted = response.json()
    assert accepted["status"] == "accepted"
    assert accepted["driver_id"] == "ali"
    assert accepted["accepted_at"]

    saved = db["orders"].items[order["order_id"]]
    assert saved["status"] == "accepted"
    assert saved["driver_id"] == "ali"

    assert len(bus.completed) == 1  # message removed from Service Bus
    assert bus.topics["pizza-palace"] == []
    assert bus.locked == []


def test_first_driver_wins(client, bus):
    add_driver(client, "ali", ["pizza-palace"])
    add_driver(client, "mona", ["pizza-palace"])
    bus.publish("pizza-palace")

    first = client.post("/drivers/ali/accept-next")
    second = client.post("/drivers/mona/accept-next")

    assert first.status_code == 200
    assert second.status_code == 404
    assert "No orders" in second.json()["detail"]


def test_accept_next_with_no_orders_returns_404(client):
    add_driver(client, "ali", ["pizza-palace"])
    assert client.post("/drivers/ali/accept-next").status_code == 404


def test_cosmos_failure_gives_the_order_back(client, bus, db):
    add_driver(client, "ali", ["pizza-palace"])
    bus.publish("pizza-palace")
    db["orders"].fail_writes = True

    response = client.post("/drivers/ali/accept-next")

    assert response.status_code == 503
    assert len(bus.topics["pizza-palace"]) == 1  # abandoned: back for other drivers
    assert bus.completed == []
    assert bus.locked == []


def test_accept_skips_restaurant_not_live_yet(client, bus):
    add_driver(client, "fahad", ["shawarma-house", "pizza-palace"])
    bus.publish("pizza-palace")

    response = client.post("/drivers/fahad/accept-next")

    assert response.status_code == 200
    assert response.json()["restaurant"] == "pizza-palace"



# ---------- Event Grid ----------


def test_accepting_an_order_publishes_order_accepted(client, bus, monkeypatch):
    published = []
    monkeypatch.setattr(main, "publish_event", lambda event_type, subject, data: published.append((event_type, subject, data)))
    add_driver(client, "sami", ["pizza-palace"])
    order = bus.publish("pizza-palace")

    client.post("/drivers/sami/accept-next")

    assert len(published) == 1
    event_type, subject, data = published[0]
    assert event_type == "QuickBite.OrderAccepted"
    assert subject == f"orders/{order['order_id']}"
    assert data["driver_id"] == "sami"
    assert data["restaurant"] == "pizza-palace"


def test_event_grid_failure_does_not_break_accepting(client, bus, monkeypatch):
    class BrokenEventGrid:
        def send(self, events):
            raise ConnectionError("Event Grid is down")

    monkeypatch.setattr(main, "EVENTGRID_ENDPOINT", "http://eventgrid.invalid/api/events")
    monkeypatch.setattr(main, "_eventgrid_client", BrokenEventGrid())
    add_driver(client, "sami", ["pizza-palace"])
    bus.publish("pizza-palace")

    response = client.post("/drivers/sami/accept-next")

    assert response.status_code == 200  # the order is still accepted
    assert len(bus.completed) == 1



# ---------- Picking a specific order ----------


def test_driver_picks_a_specific_order(client, bus):
    add_driver(client, "sami", ["pizza-palace"])
    bus.publish("pizza-palace", "Sara")
    khalid = bus.publish("pizza-palace", "Khalid")
    bus.publish("pizza-palace", "Noura")

    response = client.post(f"/drivers/sami/accept/pizza-palace/{khalid['order_id']}")

    assert response.status_code == 200
    assert response.json()["customer_name"] == "Khalid"
    remaining = sorted(json.loads(str(m))["customer_name"] for m in bus.topics["pizza-palace"])
    assert remaining == ["Noura", "Sara"]  # the others were given back
    assert bus.locked == []


def test_picking_an_order_already_taken_returns_409(client, bus):
    add_driver(client, "sami", ["pizza-palace"])
    add_driver(client, "ali", ["pizza-palace"])
    order = bus.publish("pizza-palace")

    assert client.post(f"/drivers/ali/accept/pizza-palace/{order['order_id']}").status_code == 200
    assert client.post(f"/drivers/sami/accept/pizza-palace/{order['order_id']}").status_code == 409  # too late


def test_driver_cannot_pick_from_a_restaurant_they_dont_serve(client, bus):
    add_driver(client, "sami", ["burger-barn"])
    order = bus.publish("pizza-palace")
    assert client.post(f"/drivers/sami/accept/pizza-palace/{order['order_id']}").status_code == 403
