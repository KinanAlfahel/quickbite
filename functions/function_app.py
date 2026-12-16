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
        "archived_at": datetime.now(timezone.utc).isoformat(),
    }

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