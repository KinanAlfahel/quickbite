"""Unit tests for the Management API with fake Cosmos DB, fake Service Bus and a temporary config file."""

import json
from datetime import datetime, timedelta, timezone

import main
import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError
from azure.servicebus.exceptions import MessagingEntityNotFoundError
from fastapi.testclient import TestClient

PIN = {"X-Admin-Pin": "1234"}
ORIGINAL_TOPICS = ["pizza-palace", "burger-barn", "sushi-spot"]

# ---------- Fake Cosmos DB ----------


class FakeContainer:
    def __init__(self, items=None):
        self.items = {item["id"]: dict(item) for item in (items or [])}

    def read_all_items(self):
        return [dict(item) for item in self.items.values()]


    def read_item(self, item, partition_key):
        if item not in self.items:
            raise CosmosResourceNotFoundError(status_code=404, message="Not found")
        return dict(self.items[item])

    def create_item(self, body):
        if body["id"] in self.items:
            raise CosmosResourceExistsError(status_code=409, message="Conflict")
        self.items[body["id"]] = dict(body)
        return body

    def upsert_item(self, body):
        self.items[body["id"]] = dict(body)
        return body

    def delete_item(self, item, partition_key):
        self.items.pop(item, None)

    def query_items(self, query, parameters=None, enable_cross_partition_query=False):
        items = self.read_all_items()
        for parameter in parameters or []:
            if parameter["name"] == "@restaurant":
                items = [i for i in items if i["restaurant"] == parameter["value"]]
        return items


# ---------- Fake Service Bus (only used to check if a topic is live) ----------


class FakeReceiver:
    def __init__(self, bus, topic):
        self.bus = bus
        self.topic = topic

    def __enter__(self):
        if self.topic not in self.bus.live_topics:
            raise MessagingEntityNotFoundError(message=f"Topic '{self.topic}' not found")
        return self

    def __exit__(self, *args):
        return False

    def peek_messages(self, max_message_count=1):
        return []


class FakeDeadLetter:
    def __init__(self, order, sequence_number, reason="TTLExpiredException"):
        self.body = json.dumps(order)
        self.sequence_number = sequence_number
        self.dead_letter_reason = reason
        self.dead_letter_error_description = "Message expired"
        self.enqueued_time_utc = datetime.now(timezone.utc)

    def __str__(self):
        return self.body


class FakeDeadLetterReceiver(FakeReceiver):
    def peek_messages(self, max_message_count=1):
        return list(self.bus.dead_letters.get(self.topic, []))

    def receive_messages(self, max_message_count=1, max_wait_time=None):
        return list(self.bus.dead_letters.get(self.topic, []))

    def abandon_message(self, message):
        pass  # stays in the dead-letter queue

    def complete_message(self, message):
        self.bus.dead_letters[self.topic].remove(message)


class FakeSender:
    def __init__(self, bus, topic):
        self.bus = bus
        self.topic = topic

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_messages(self, message):
        self.bus.sent.append((self.topic, message))


class FakeServiceBus:
    def __init__(self, live_topics):
        self.live_topics = set(live_topics)
        self.dead_letters = {}  # topic -> list of FakeDeadLetter
        self.sent = []  # (topic, message) sent to topics

    def get_subscription_receiver(self, topic_name, subscription_name, sub_queue=None):
        if sub_queue is not None:
            return FakeDeadLetterReceiver(self, topic_name)
        return FakeReceiver(self, topic_name)

    def get_topic_sender(self, topic_name):
        return FakeSender(self, topic_name)


# ---------- Helpers ----------


def minutes_ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def make_order(order_id, restaurant, status, created_min_ago, items, driver=None, accepted_after_min=None):
    order = {
        "id": order_id,
        "order_id": order_id,
        "restaurant": restaurant,
        "customer_name": "Sara",
        "delivery_address": "Riyadh",
        "items": items,
        "status": status,
        "created_at": minutes_ago(created_min_ago),
    }
    if driver:
        order["driver_id"] = driver
        order["accepted_at"] = minutes_ago(created_min_ago - accepted_after_min)
    return order


SAMPLE_ORDERS = [
    # accepted by ali, 10 minutes after it was placed
    make_order("o1", "pizza-palace", "accepted", 30, [{"name": "Margherita", "quantity": 2}], "ali", 10),
    # placed 5 minutes ago, nobody accepted yet -> waiting
    make_order("o2", "pizza-palace", "placed", 5, [{"name": "Margherita", "quantity": 1}, {"name": "Pepperoni", "quantity": 1}]),
    # placed 2 hours ago, never accepted -> expired (TTL is 1 hour)
    make_order("o3", "burger-barn", "placed", 120, [{"name": "Fries", "quantity": 3}]),
    # accepted by mona, 20 minutes after it was placed
    make_order("o4", "burger-barn", "accepted", 50, [{"name": "Classic Burger", "quantity": 1}], "mona", 20),
]


# ---------- Fixtures ----------


@pytest.fixture
def db(monkeypatch):
    containers = {
        "restaurants": FakeContainer([
            {"id": "pizza-palace", "name": "Pizza Palace", "emoji": "🍕", "menu": ["Margherita", "Pepperoni"], "status": "active"},
            {"id": "burger-barn", "name": "Burger Barn", "emoji": "🍔", "menu": ["Classic Burger", "Fries"], "status": "active"},
        ]),
        "drivers": FakeContainer([{"id": "ali", "restaurants": ["pizza-palace"]}]),
        "orders": FakeContainer(),
    }
    monkeypatch.setattr(main, "containers", containers)
    return containers


@pytest.fixture
def bus(monkeypatch):
    fake = FakeServiceBus(live_topics=ORIGINAL_TOPICS)
    monkeypatch.setattr(main, "servicebus_client", fake)
    return fake


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    """A temporary copy of servicebus-config.json, so the real file is never touched."""
    path = tmp_path / "servicebus-config.json"
    config = {
        "UserConfig": {
            "Namespaces": [{
                "Name": "sbemulatorns",
                "Queues": [{"Name": "orders-archive", "Properties": {}}],
                "Topics": [{"Name": t, "Properties": {}, "Subscriptions": []} for t in ORIGINAL_TOPICS],
            }],
            "Logging": {"Type": "File"},
        }
    }
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(main, "SERVICEBUS_CONFIG_PATH", str(path))
    return path


@pytest.fixture
def client(db, bus, config_file, monkeypatch):
    monkeypatch.setattr(main, "ADMIN_PIN", "1234")
    return TestClient(main.app)


def topics_in(config_file):
    config = json.loads(config_file.read_text(encoding="utf-8"))
    return {t["Name"]: t for t in config["UserConfig"]["Namespaces"][0]["Topics"]}


# ---------- Public + PIN ----------


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_public_restaurants_lists_only_active_ones(client, db):
    db["restaurants"].upsert_item({"id": "kabsa-corner", "name": "Kabsa Corner", "emoji": "🍛", "menu": ["Kabsa"], "status": "pending-restart"})
    restaurants = client.get("/restaurants").json()
    assert [r["id"] for r in restaurants] == ["burger-barn", "pizza-palace"]  # sorted by name, no pending one
    assert set(restaurants[0]) == {"id", "name", "emoji", "menu"}  # no internal fields


@pytest.mark.parametrize("headers", [{}, {"X-Admin-Pin": "0000"}])
def test_admin_endpoints_need_the_right_pin(client, headers):
    assert client.post("/admin/login", headers=headers).status_code == 401
    assert client.get("/admin/drivers", headers=headers).status_code == 401
    assert client.get("/admin/orders", headers=headers).status_code == 401


def test_login_with_correct_pin(client):
    response = client.post("/admin/login", headers=PIN)
    assert response.status_code == 200
    assert response.json() == {"ok": True}


# ---------- Restaurants ----------


def test_create_restaurant_saves_it_and_writes_the_topic(client, db, config_file):
    response = client.post(
        "/admin/restaurants",
        headers=PIN,
        json={"name": "Kabsa Corner", "emoji": "🍛", "menu": ["Chicken Kabsa", " Chicken Kabsa ", "", "Lamb Mandi"]},
    )

    assert response.status_code == 201
    restaurant = response.json()
    assert restaurant["id"] == "kabsa-corner"
    assert restaurant["status"] == "pending-restart"
    assert restaurant["menu"] == ["Chicken Kabsa", "Lamb Mandi"]  # trimmed, no blanks, no duplicates
    assert "kabsa-corner" in db["restaurants"].items

    topic = topics_in(config_file)["kabsa-corner"]
    subscriptions = {s["Name"]: s["Properties"] for s in topic["Subscriptions"]}
    assert set(subscriptions) == {"drivers", "archive"}
    assert subscriptions["archive"]["ForwardTo"] == "orders-archive"
    assert subscriptions["drivers"]["ForwardTo"] == ""


def test_duplicate_restaurant_returns_409(client, config_file):
    response = client.post("/admin/restaurants", headers=PIN, json={"name": "Pizza Palace", "menu": ["Margherita"]})
    assert response.status_code == 409
    assert len(topics_in(config_file)) == len(ORIGINAL_TOPICS)  # config unchanged


def test_new_restaurant_becomes_active_after_restart(client, bus):
    client.post("/admin/restaurants", headers=PIN, json={"name": "Kabsa Corner", "menu": ["Kabsa"]})
    assert "kabsa-corner" not in [r["id"] for r in client.get("/restaurants").json()]

    bus.live_topics.add("kabsa-corner")  # simulates: docker compose restart servicebus

    assert "kabsa-corner" in [r["id"] for r in client.get("/restaurants").json()]
    admin_view = {r["id"]: r for r in client.get("/admin/restaurants", headers=PIN).json()}
    assert admin_view["kabsa-corner"]["status"] == "active"


def test_update_menu(client, db):
    response = client.put("/admin/restaurants/pizza-palace/menu", headers=PIN, json={"menu": ["Margherita", "Calzone"]})
    assert response.status_code == 200
    assert db["restaurants"].items["pizza-palace"]["menu"] == ["Margherita", "Calzone"]


def test_update_menu_of_unknown_restaurant_returns_404(client):
    response = client.put("/admin/restaurants/taco-town/menu", headers=PIN, json={"menu": ["Taco"]})
    assert response.status_code == 404


# ---------- Drivers ----------


def test_create_and_list_drivers(client):
    response = client.post("/admin/drivers", headers=PIN, json={"id": "fahad", "restaurants": ["burger-barn"]})
    assert response.status_code == 201
    drivers = client.get("/admin/drivers", headers=PIN).json()
    assert [d["id"] for d in drivers] == ["ali", "fahad"]  # sorted


def test_duplicate_driver_returns_409(client):
    response = client.post("/admin/drivers", headers=PIN, json={"id": "ali", "restaurants": ["pizza-palace"]})
    assert response.status_code == 409


def test_driver_with_unknown_restaurant_returns_422(client):
    response = client.post("/admin/drivers", headers=PIN, json={"id": "fahad", "restaurants": ["taco-town"]})
    assert response.status_code == 422
    assert "taco-town" in response.json()["detail"]


def test_driver_name_must_be_lowercase(client):
    response = client.post("/admin/drivers", headers=PIN, json={"id": "Fahad Ali", "restaurants": ["burger-barn"]})
    assert response.status_code == 422


# ---------- Orders ----------


@pytest.fixture
def with_orders(db):
    for order in SAMPLE_ORDERS:
        db["orders"].upsert_item(order)


def test_orders_get_live_status_newest_first(client, with_orders):
    orders = client.get("/admin/orders", headers=PIN).json()
    assert [o["id"] for o in orders] == ["o2", "o1", "o4", "o3"]  # newest first
    status = {o["id"]: o["status"] for o in orders}
    assert status == {"o1": "accepted", "o2": "waiting", "o3": "expired", "o4": "accepted"}


def test_orders_filters(client, with_orders):
    def ids(**params):
        return {o["id"] for o in client.get("/admin/orders", headers=PIN, params=params).json()}

    assert ids(status="accepted") == {"o1", "o4"}
    assert ids(status="expired") == {"o3"}
    assert ids(restaurant="pizza-palace") == {"o1", "o2"}
    assert ids(driver_id="mona") == {"o4"}
    assert ids(restaurant="burger-barn", status="waiting") == set()


def test_invalid_status_filter_returns_422(client):
    assert client.get("/admin/orders", headers=PIN, params={"status": "lost"}).status_code == 422


# ---------- Reports ----------


def test_report_summary(client, with_orders):
    report = client.get("/admin/reports/summary", headers=PIN).json()

    assert report["total_orders"] == 4
    assert report["by_status"] == {"waiting": 1, "accepted": 2, "expired": 1, "cancelled": 0}
    assert report["acceptance_rate_percent"] == 50.0
    assert report["avg_minutes_to_accept"] == 15.0  # (10 + 20) / 2

    by_restaurant = {r["restaurant"]: r for r in report["by_restaurant"]}
    assert by_restaurant["pizza-palace"]["total"] == 2
    assert by_restaurant["pizza-palace"]["name"] == "🍕 Pizza Palace"
    assert by_restaurant["burger-barn"]["expired"] == 1

    assert {d["driver_id"]: d["accepted"] for d in report["by_driver"]} == {"ali": 1, "mona": 1}
    top = {i["name"]: i["quantity"] for i in report["top_items"]}
    assert top["Margherita"] == 3
    assert top["Fries"] == 3


def test_report_with_no_orders(client):
    report = client.get("/admin/reports/summary", headers=PIN).json()
    assert report["total_orders"] == 0
    assert report["acceptance_rate_percent"] == 0
    assert report["avg_minutes_to_accept"] is None
    assert report["by_restaurant"] == []



# ---------- Event Grid ----------


def test_creating_a_restaurant_publishes_restaurant_created(client, monkeypatch):
    published = []
    monkeypatch.setattr(main, "publish_event", lambda event_type, subject, data: published.append((event_type, subject, data)))

    client.post("/admin/restaurants", headers=PIN, json={"name": "Falafel Stop", "menu": ["Falafel Wrap", "Hummus"]})

    assert published == [
        ("QuickBite.RestaurantCreated", "restaurants/falafel-stop", {"restaurant_id": "falafel-stop", "name": "Falafel Stop", "menu_items": 2})
    ]



# ---------- Edit drivers and restaurants ----------


def test_update_driver_restaurants(client, db):
    response = client.put("/admin/drivers/ali", headers=PIN, json={"restaurants": ["pizza-palace", "burger-barn"]})
    assert response.status_code == 200
    assert db["drivers"].items["ali"]["restaurants"] == ["burger-barn", "pizza-palace"]  # sorted


def test_update_unknown_driver_returns_404(client):
    response = client.put("/admin/drivers/nobody", headers=PIN, json={"restaurants": ["pizza-palace"]})
    assert response.status_code == 404


def test_update_driver_with_unknown_restaurant_returns_422(client, db):
    response = client.put("/admin/drivers/ali", headers=PIN, json={"restaurants": ["taco-town"]})
    assert response.status_code == 422
    assert db["drivers"].items["ali"]["restaurants"] == ["pizza-palace"]  # unchanged


def test_update_restaurant_keeps_its_topic_id(client, db):
    response = client.put(
        "/admin/restaurants/pizza-palace",
        headers=PIN,
        json={"name": "Pizza Palace Riyadh", "emoji": "🍕", "menu": ["Margherita", "Four Cheese", " Margherita "]},
    )
    assert response.status_code == 200
    saved = db["restaurants"].items["pizza-palace"]  # same id = same Service Bus topic
    assert saved["name"] == "Pizza Palace Riyadh"
    assert saved["menu"] == ["Margherita", "Four Cheese"]  # trimmed, no duplicates
    assert len(db["restaurants"].items) == 2  # nothing added or renamed


def test_update_unknown_restaurant_returns_404(client):
    response = client.put("/admin/restaurants/taco-town", headers=PIN, json={"name": "Taco Town", "menu": ["Taco"]})
    assert response.status_code == 404


def test_edit_endpoints_need_the_pin(client):
    assert client.put("/admin/drivers/ali", json={"restaurants": ["pizza-palace"]}).status_code == 401
    assert client.put("/admin/restaurants/pizza-palace", json={"name": "Hacked", "menu": ["X"]}).status_code == 401



# ---------- Dead-letter handling ----------


def dead_letter(bus, restaurant, order_id, sequence_number, customer="Sara"):
    order = {
        "order_id": order_id,
        "restaurant": restaurant,
        "customer_name": customer,
        "items": [{"name": "Margherita", "quantity": 1}],
        "status": "placed",
        "created_at": minutes_ago(90),  # older than the 1-hour TTL
    }
    bus.dead_letters.setdefault(restaurant, []).append(FakeDeadLetter(order, sequence_number))
    return order


def test_dead_letters_are_listed_with_a_readable_reason(client, bus):
    dead_letter(bus, "pizza-palace", "o9", 42)

    letters = client.get("/admin/dead-letters", headers=PIN).json()

    assert len(letters) == 1
    assert letters[0]["sequence_number"] == 42
    assert letters[0]["reason"] == "TTLExpiredException"
    assert letters[0]["reason_text"].startswith("Expired")
    assert letters[0]["order"]["order_id"] == "o9"
    assert len(bus.dead_letters["pizza-palace"]) == 1  # peek only: nothing removed


def test_resubmit_sends_the_order_back_and_empties_the_dlq(client, bus, db):
    order = dead_letter(bus, "pizza-palace", "o9", 42)
    db["orders"].upsert_item({**order, "id": "o9"})

    response = client.post("/admin/dead-letters/pizza-palace/42/resubmit", headers=PIN)

    assert response.status_code == 200
    assert bus.dead_letters["pizza-palace"] == []  # completed: gone from the DLQ
    topic, message = bus.sent[0]
    assert topic == "pizza-palace"
    assert message.message_id == "o9"
    assert db["orders"].items["o9"]["resubmitted_at"]
    statuses = {o["id"]: o["status"] for o in client.get("/admin/orders", headers=PIN).json()}
    assert statuses["o9"] == "waiting"  # the resubmit restarted the clock


def test_cancel_empties_the_dlq_marks_cancelled_and_publishes_an_event(client, bus, db, monkeypatch):
    published = []
    monkeypatch.setattr(main, "publish_event", lambda event_type, subject, data: published.append((event_type, subject, data)))
    order = dead_letter(bus, "pizza-palace", "o9", 42)
    db["orders"].upsert_item({**order, "id": "o9"})

    response = client.post("/admin/dead-letters/pizza-palace/42/cancel", headers=PIN)

    assert response.status_code == 200
    assert bus.dead_letters["pizza-palace"] == []
    assert bus.sent == []  # NOT sent back to the drivers
    assert db["orders"].items["o9"]["status"] == "cancelled"
    assert published[0][0] == "QuickBite.OrderCancelled"
    assert published[0][2]["order_id"] == "o9"
    statuses = {o["id"]: o["status"] for o in client.get("/admin/orders", headers=PIN).json()}
    assert statuses["o9"] == "cancelled"


def test_unknown_dead_letter_returns_404(client, bus):
    dead_letter(bus, "pizza-palace", "o9", 42)
    assert client.post("/admin/dead-letters/pizza-palace/999/resubmit", headers=PIN).status_code == 404
    assert len(bus.dead_letters["pizza-palace"]) == 1  # untouched
