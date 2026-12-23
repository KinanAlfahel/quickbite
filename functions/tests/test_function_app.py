"""Unit tests for the archive Function, with a fake Cosmos DB (no Docker, no Functions host needed)."""

import json
import logging

import function_app
import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError

# ---------- Fakes ----------


class FakeContainer:
    def __init__(self):
        self.items = {}

    def create_item(self, body):
        if body["id"] in self.items:
            raise CosmosResourceExistsError(status_code=409, message="Conflict")
        self.items[body["id"]] = dict(body)
        return body


class FakeMessage:
    """Looks like func.ServiceBusMessage for the parts the Function uses."""

    def __init__(self, body, delivery_count=1):
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.delivery_count = delivery_count

    def get_body(self):
        return self._body


def user_function(decorated):
    """Get the plain Python function behind the Azure Functions decorators."""
    return decorated.build().get_user_function() if hasattr(decorated, "build") else decorated


archive_orders = user_function(function_app.archive_orders)

ORDER = {
    "order_id": "11111111-2222-3333-4444-555555555555",
    "restaurant": "pizza-palace",
    "customer_name": "Sara",
    "delivery_address": "Olaya Street, Riyadh",
    "items": [{"name": "Margherita", "quantity": 2}],
    "status": "placed",
    "created_at": "2026-12-17T10:00:00+00:00",
}


@pytest.fixture
def container(monkeypatch):
    fake = FakeContainer()
    monkeypatch.setattr(function_app, "_orders_container", fake)
    return fake


# ---------- Tests ----------


def test_new_order_is_archived(container, caplog):
    caplog.set_level(logging.INFO)

    archive_orders(FakeMessage(ORDER, delivery_count=1))

    document = container.items[ORDER["order_id"]]
    assert document["id"] == ORDER["order_id"]
    assert document["status"] == "placed"
    assert document["items"] == ORDER["items"]
    assert document["archived_at"]
    assert "Archived order" in caplog.text


def test_accepted_order_is_never_overwritten(container, caplog):
    # A driver accepted the order BEFORE the Function archived it (a real race in event-driven systems)
    container.items[ORDER["order_id"]] = {**ORDER, "id": ORDER["order_id"], "status": "accepted", "driver_id": "ali"}
    caplog.set_level(logging.INFO)

    archive_orders(FakeMessage(ORDER))  # no exception: the message is completed, not retried

    assert container.items[ORDER["order_id"]]["status"] == "accepted"
    assert container.items[ORDER["order_id"]]["driver_id"] == "ali"
    assert "already exists" in caplog.text


def test_same_message_twice_is_archived_once(container):
    archive_orders(FakeMessage(ORDER, delivery_count=1))
    archive_orders(FakeMessage(ORDER, delivery_count=2))  # e.g. redelivered after a timeout
    assert len(container.items) == 1


def test_works_for_any_restaurant(container):
    new_restaurant_order = {**ORDER, "order_id": "abc-123", "restaurant": "kabsa-corner"}
    archive_orders(FakeMessage(new_restaurant_order))
    assert container.items["abc-123"]["restaurant"] == "kabsa-corner"


def test_broken_message_raises_so_service_bus_retries_it(container):
    with pytest.raises(json.JSONDecodeError):
        archive_orders(FakeMessage(b"this is not json"))
    assert container.items == {}


def test_cosmos_connection_is_created_once(monkeypatch):
    calls = []

    class FakeDatabase:
        def create_container_if_not_exists(self, id, partition_key):
            calls.append(("container", id, partition_key.path))
            return FakeContainer()

    class FakeCosmosClient:
        def __init__(self, endpoint, credential, enable_endpoint_discovery=True):
            calls.append(("client", endpoint))

        def create_database_if_not_exists(self, name):
            calls.append(("database", name))
            return FakeDatabase()

    monkeypatch.setattr(function_app, "CosmosClient", FakeCosmosClient)
    monkeypatch.setattr(function_app, "_orders_container", None)
    monkeypatch.setenv("COSMOS_ENDPOINT", "http://localhost:8081")
    monkeypatch.setenv("COSMOS_KEY", "test-key")
    monkeypatch.setenv("COSMOS_DATABASE", "quickbite")
    monkeypatch.setenv("COSMOS_CONTAINER", "orders")

    first = function_app.get_orders_container()
    second = function_app.get_orders_container()

    assert first is second
    assert calls == [
        ("client", "http://localhost:8081"),
        ("database", "quickbite"),
        ("container", "orders", "/restaurant"),
    ]



# ---------- Event Grid subscribers ----------


class FakeEvent:
    """Looks like func.EventGridEvent for the parts the Functions use."""

    def __init__(self, event_type, data, event_id="evt-1", subject="orders/abc-123"):
        self.event_type = event_type
        self.id = event_id
        self.subject = subject
        self._data = data

    def get_json(self):
        return self._data


notify_customer = user_function(function_app.notify_customer)
audit_log = user_function(function_app.audit_log)

ACCEPTED = {"order_id": "abc-123", "restaurant": "pizza-palace", "driver_id": "sami", "customer_name": "Sara"}


@pytest.fixture
def notifications(monkeypatch):
    fake = FakeContainer()
    monkeypatch.setattr(function_app, "_notifications_container", fake)
    return fake


def test_order_accepted_creates_a_customer_notification(notifications):
    notify_customer(FakeEvent("QuickBite.OrderAccepted", ACCEPTED))

    note = notifications.items["evt-1"]  # stored under the Event Grid event id
    assert note["order_id"] == "abc-123"
    assert note["type"] == "OrderAccepted"
    assert "sami" in note["message"]
    assert "pizza-palace" in note["message"]


def test_other_event_types_are_ignored(notifications):
    notify_customer(FakeEvent("QuickBite.RestaurantCreated", {"restaurant_id": "kabsa-corner"}))
    assert notifications.items == {}


def test_redelivered_event_is_stored_once(notifications):
    notify_customer(FakeEvent("QuickBite.OrderAccepted", ACCEPTED))
    notify_customer(FakeEvent("QuickBite.OrderAccepted", ACCEPTED))  # Event Grid retried the same event
    assert len(notifications.items) == 1


def test_audit_log_records_every_event(caplog):
    caplog.set_level(logging.INFO)
    audit_log(FakeEvent("QuickBite.RestaurantCreated", {"restaurant_id": "kabsa-corner"}, subject="restaurants/kabsa-corner"))
    assert "AUDIT QuickBite.RestaurantCreated" in caplog.text
    assert "restaurants/kabsa-corner" in caplog.text



def test_order_cancelled_tells_the_customer(notifications):
    data = {"order_id": "abc-123", "restaurant": "pizza-palace", "reason": "no driver was available"}
    notify_customer(FakeEvent("QuickBite.OrderCancelled", data, event_id="evt-9"))

    note = notifications.items["evt-9"]
    assert note["type"] == "OrderCancelled"
    assert note["order_id"] == "abc-123"
    assert "cancelled" in note["message"]
