import json
import logging
import os
from datetime import datetime, timezone

import azure.functions as func
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceExistsError

app = func.FunctionApp()

_orders_container = None


def get_orders_container():
    """Connect to Cosmos DB once and reuse the connection."""
    global _orders_container
    if _orders_container is None:
        client = CosmosClient(
            os.environ["COSMOS_ENDPOINT"],
            credential=os.environ["COSMOS_KEY"],
            enable_endpoint_discovery=False,
        )
        database = client.create_database_if_not_exists(os.environ.get("COSMOS_DATABASE", "quickbite"))
        _orders_container = database.create_container_if_not_exists(
            id=os.environ.get("COSMOS_CONTAINER", "orders"),
            partition_key=PartitionKey(path="/restaurant"),
        )
    return _orders_container


# ONE function for ALL restaurants: every topic's "archive" subscription
# auto-forwards into the "orders-archive" queue.
@app.function_name(name="archive_orders")
@app.service_bus_queue_trigger(
    arg_name="msg",
    queue_name="orders-archive",
    connection="ServiceBusConnection",
)
def archive_orders(msg: func.ServiceBusMessage):
    order = json.loads(msg.get_body().decode("utf-8"))
    document = {
        **order,
        "id": order["order_id"],
        "archived_at": datetime.now(timezone.utc).isoformat(),    }

    try:
        # create_item (not upsert) so we never overwrite an order a driver already accepted
        get_orders_container().create_item(document)
    except CosmosResourceExistsError:
        logging.info("Order %s already exists in Cosmos DB, skipping.", order["order_id"])
        return

    logging.info(
        "Archived order %s for %s (delivery count: %s)",
        order["order_id"],
        order["restaurant"],
        msg.delivery_count,
    )



# ---------- Event Grid subscribers: react to things that HAPPENED ----------

_notifications_container = None


def get_notifications_container():
    """Cosmos DB container for customer notifications (partition key = order id)."""
    global _notifications_container
    if _notifications_container is None:
        client = CosmosClient(
            os.environ["COSMOS_ENDPOINT"],
            credential=os.environ["COSMOS_KEY"],
            enable_endpoint_discovery=False,
        )
        database = client.create_database_if_not_exists(os.environ.get("COSMOS_DATABASE", "quickbite"))
        _notifications_container = database.create_container_if_not_exists(
            id="notifications",
            partition_key=PartitionKey(path="/order_id"),
        )
    return _notifications_container


# What the customer reads for each event type (other types are ignored)
CUSTOMER_MESSAGES = {
    "QuickBite.OrderAccepted": lambda d: f"Your {d['restaurant']} order was accepted. Driver: {d['driver_id']} 🛵",
    "QuickBite.OrderCancelled": lambda d: f"Sorry, your {d['restaurant']} order was cancelled: {d.get('reason', 'no driver was available')}.",
}


@app.function_name(name="notify_customer")
@app.event_grid_trigger(arg_name="event")
def notify_customer(event: func.EventGridEvent):
    """Subscriber 1: write a notification the customer sees under "My orders"."""
    build_message = CUSTOMER_MESSAGES.get(event.event_type)
    if build_message is None:
        logging.info("notify_customer: ignoring %s", event.event_type)
        return

    data = event.get_json()
    notification = {
        "id": event.id,  # the Event Grid event id: a redelivered event is stored only once
        "order_id": data["order_id"],
        "type": event.event_type.split(".")[-1],  # "OrderAccepted" / "OrderCancelled"
        "message": build_message(data),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        get_notifications_container().create_item(notification)
    except CosmosResourceExistsError:
        logging.info("Notification %s already stored, skipping.", event.id)
        return
    logging.info("Notified customer of order %s: %s", data["order_id"], notification["message"])


@app.function_name(name="audit_log")
@app.event_grid_trigger(arg_name="event")
def audit_log(event: func.EventGridEvent):
    """Subscriber 2: record EVERY event (shows fan-out: the publisher doesn't know this exists)."""
    logging.info("AUDIT %s | subject=%s | data=%s", event.event_type, event.subject, json.dumps(event.get_json()))
