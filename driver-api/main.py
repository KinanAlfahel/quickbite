"""QuickBite Driver API: drivers choose restaurants, see waiting orders and accept them (competing consumers)."""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from azure.core.credentials import AzureKeyCredential
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from azure.eventgrid import EventGridEvent, EventGridPublisherClient
from azure.servicebus import ServiceBusClient
from azure.servicebus.exceptions import ServiceBusError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

SERVICEBUS_CONNECTION_STRING = os.getenv(
    "SERVICEBUS_CONNECTION_STRING",
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;",
)
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT", "http://localhost:8081")
COSMOS_KEY = os.getenv(
    "COSMOS_KEY",
    "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw==",
)
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "quickbite")
DRIVERS_SUBSCRIPTION = "drivers"
EVENTGRID_ENDPOINT = os.getenv("EVENTGRID_ENDPOINT", "")  # empty = don't publish events
EVENTGRID_KEY = os.getenv("EVENTGRID_KEY", "local-dev")

logger = logging.getLogger("driver-api")
_eventgrid_client = None


def publish_event(event_type: str, subject: str, data: dict) -> None:
    """Announce something that HAPPENED. Never breaks the request: the order is already accepted."""
    global _eventgrid_client
    if not EVENTGRID_ENDPOINT:
        return
    try:
        if _eventgrid_client is None:
            _eventgrid_client = EventGridPublisherClient(EVENTGRID_ENDPOINT, AzureKeyCredential(EVENTGRID_KEY))
        _eventgrid_client.send(EventGridEvent(event_type=event_type, subject=subject, data=data, data_version="1.0"))
    except Exception:
        logger.warning("Could not publish %s for %s", event_type, subject, exc_info=True)

RestaurantId = Annotated[str, Field(pattern=r"^[a-z0-9-]{3,50}$")]

servicebus_client = None
containers = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global servicebus_client
    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)
    cosmos = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY, enable_endpoint_discovery=False)
    database = cosmos.create_database_if_not_exists(COSMOS_DATABASE)
    containers["orders"] = database.create_container_if_not_exists(id="orders", partition_key=PartitionKey(path="/restaurant"))
    containers["drivers"] = database.create_container_if_not_exists(id="drivers", partition_key=PartitionKey(path="/id"))
    containers["restaurants"] = database.create_container_if_not_exists(id="restaurants", partition_key=PartitionKey(path="/id"))
    yield
    servicebus_client.close()


app = FastAPI(title="QuickBite Driver API", version="2.0.0", lifespan=lifespan)


class DriverRestaurants(BaseModel):
    restaurants: list[RestaurantId] = Field(min_length=1)


def now():
    return datetime.now(UTC).isoformat()


def clean(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def get_driver(driver_id: str) -> dict:
    try:
        return containers["drivers"].read_item(item=driver_id, partition_key=driver_id)
    except CosmosResourceNotFoundError:
        raise HTTPException(status_code=404, detail=f"Driver '{driver_id}' not found. Choose restaurants first.")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.put("/drivers/{driver_id}/restaurants")
def set_restaurants(driver_id: str, body: DriverRestaurants):
    known = {r["id"] for r in containers["restaurants"].read_all_items()}
    unknown = [r for r in body.restaurants if r not in known]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown restaurant(s): {', '.join(unknown)}")
    driver = {"id": driver_id, "restaurants": sorted(set(body.restaurants)), "updated_at": now()}
    containers["drivers"].upsert_item(driver)
    return driver


@app.get("/drivers/{driver_id}")
def read_driver(driver_id: str):
    return clean(get_driver(driver_id))


@app.get("/drivers/{driver_id}/available-orders")
def available_orders(driver_id: str):
    """PEEK only: shows waiting orders without removing them."""
    driver = get_driver(driver_id)
    orders = []
    for restaurant in driver["restaurants"]:
        try:
            with servicebus_client.get_subscription_receiver(
                topic_name=restaurant, subscription_name=DRIVERS_SUBSCRIPTION
            ) as receiver:
                for message in receiver.peek_messages(max_message_count=20):
                    orders.append(json.loads(str(message)))
        except ServiceBusError:
            continue  # topic not live yet (new restaurant waiting for a Service Bus restart)
    return orders


def finish_accept(receiver, message, driver_id: str) -> dict:
    """Shared by both accept endpoints: save as accepted, complete the message, publish OrderAccepted."""
    order = json.loads(str(message))
    order.update({
        "id": order["order_id"],
        "status": "accepted",
        "driver_id": driver_id,
        "accepted_at": now(),
    })
    try:
        containers["orders"].upsert_item(order)
    except Exception:
        receiver.abandon_message(message)  # give it back to other drivers
        raise HTTPException(status_code=503, detail="Could not save the order. It was returned for other drivers.")
    receiver.complete_message(message)  # removes it from Service Bus: this driver won
    publish_event(
        "QuickBite.OrderAccepted",
        subject=f"orders/{order['order_id']}",
        data={
            "order_id": order["order_id"],
            "restaurant": order["restaurant"],
            "driver_id": driver_id,
            "customer_name": order.get("customer_name"),
            "accepted_at": order["accepted_at"],
        },
    )
    return clean(order)


@app.post("/drivers/{driver_id}/accept-next")
def accept_next(driver_id: str):
    """Competing consumers: receive in peek-lock mode; the first driver to complete the message wins."""
    driver = get_driver(driver_id)
    for restaurant in driver["restaurants"]:
        try:
            receiver = servicebus_client.get_subscription_receiver(
                topic_name=restaurant, subscription_name=DRIVERS_SUBSCRIPTION
            )
            with receiver:
                messages = receiver.receive_messages(max_message_count=1, max_wait_time=2)
                if not messages:
                    continue
                return finish_accept(receiver, messages[0], driver_id)
        except HTTPException:
            raise
        except ServiceBusError:
            continue  # topic not live yet
    raise HTTPException(status_code=404, detail="No orders are waiting at your restaurants right now.")


@app.post("/drivers/{driver_id}/accept/{restaurant}/{order_id}")
def accept_order(driver_id: str, restaurant: str, order_id: str):
    """The driver picks ONE specific order. Still competing consumers: the first driver to complete it wins."""
    driver = get_driver(driver_id)
    if restaurant not in driver["restaurants"]:
        raise HTTPException(status_code=403, detail=f"You don't deliver for {restaurant}.")
    try:
        receiver = servicebus_client.get_subscription_receiver(
            topic_name=restaurant, subscription_name=DRIVERS_SUBSCRIPTION
        )
        with receiver:
            messages = receiver.receive_messages(max_message_count=20, max_wait_time=2)
            target = None
            for message in messages:
                if target is None and json.loads(str(message)).get("order_id") == order_id:
                    target = message
                else:
                    receiver.abandon_message(message)  # not the chosen one: give it straight back
            if target is not None:
                return finish_accept(receiver, target, driver_id)
    except HTTPException:
        raise
    except ServiceBusError:
        pass
    raise HTTPException(status_code=409, detail="Too late: this order is no longer available. Another driver may have taken it.")
