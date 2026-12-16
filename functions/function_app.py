"""QuickBite Functions - archive every order from Service Bus into Cosmos DB."""

import json
import logging
import os
from datetime import datetime, timezone

import azure.functions as func
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceExistsError
app = func.FunctionApp()

# --- Cosmos DB setup ---------------------------------------------------------

_container = None


def get_orders_container():
    """Connect to Cosmos DB once and reuse the connection for every message.

    Creates the database and container if they don't exist yet.
    """
    global _container
    if _container is None:
        client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=os.environ["COSMOS_KEY"])
        database = client.create_database_if_not_exists(id=os.environ["COSMOS_DATABASE"])
        _container = database.create_container_if_not_exists(
            id=os.environ["COSMOS_CONTAINER"],
            partition_key=PartitionKey(path="/restaurant"),
        )
    return _container


def save_order(msg: func.ServiceBusMessage) -> None:
    """Shared logic: turn a Service Bus message into a Cosmos DB document."""
    order = json.loads(msg.get_body().decode("utf-8"))

    document = {
        **order,
        "id": order["order_id"],  # Cosmos DB requires an 'id' field
        "archived_at": datetime.now(timezone.utc).isoformat(),
    }

       # create_item = insert only, never overwrite.
    # - Service Bus delivers "at least once", so the same message could arrive twice:
    #   the repeat finds the existing document and is skipped (idempotent).
    # - The Driver API may already have saved this order as "accepted":
    #   we must not overwrite that with "placed" (avoids a race condition).
    try:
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


# --- One trigger per restaurant topic (all read the 'archive' subscription) --


@app.function_name(name="archive_pizza_palace")
@app.service_bus_topic_trigger(
    arg_name="msg",
    topic_name="pizza-palace",
    subscription_name="archive",
    connection="ServiceBusConnection",
)
def archive_pizza_palace(msg: func.ServiceBusMessage) -> None:
    save_order(msg)


@app.function_name(name="archive_burger_barn")
@app.service_bus_topic_trigger(
    arg_name="msg",
    topic_name="burger-barn",
    subscription_name="archive",
    connection="ServiceBusConnection",
)
def archive_burger_barn(msg: func.ServiceBusMessage) -> None:
    save_order(msg)


@app.function_name(name="archive_sushi_spot")
@app.service_bus_topic_trigger(
    arg_name="msg",
    topic_name="sushi-spot",
    subscription_name="archive",
    connection="ServiceBusConnection",
)
def archive_sushi_spot(msg: func.ServiceBusMessage) -> None:
    save_order(msg)