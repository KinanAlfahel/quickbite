"""QuickBite Driver API - drivers choose restaurants, see orders, and accept them.

"First driver wins" is handled by Service Bus itself (competing consumers):
all drivers share each restaurant's 'drivers' subscription, and a received
message is locked to one receiver until it is completed or abandoned.
"""

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal, get_args

from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from azure.servicebus import ServiceBusClient
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

# --- Configuration -----------------------------------------------------------

RestaurantName = Literal["pizza-palace", "burger-barn", "sushi-spot"]
RESTAURANTS = list(get_args(RestaurantName))
DRIVERS_SUBSCRIPTION = "drivers"

SERVICEBUS_CONNECTION_STRING = os.getenv(
    "SERVICEBUS_CONNECTION_STRING",
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;",
)
COSMOS_ENDPOINT = os.getenv("COSMOS_ENDPOINT", "http://localhost:8081")
# Well-known Cosmos DB emulator key (public, not a secret).
COSMOS_KEY = os.getenv(
    "COSMOS_KEY",
    "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw==",
)
COSMOS_DATABASE = os.getenv("COSMOS_DATABASE", "quickbite")

# --- Data models -------------------------------------------------------------


class DriverRestaurants(BaseModel):
    """The restaurants a driver chooses to deliver for."""

    restaurants: list[RestaurantName] = Field(min_length=1, examples=[["pizza-palace", "burger-barn"]])


# --- App setup ---------------------------------------------------------------

servicebus_client: ServiceBusClient | None = None
orders_container = None
drivers_container = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connect to Service Bus and Cosmos DB once at startup."""
    global servicebus_client, orders_container, drivers_container

    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)

    # enable_endpoint_discovery=False: always use the endpoint we give,
    # which is needed when the emulator runs in another container.
    cosmos = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY, enable_endpoint_discovery=False)
    database = cosmos.create_database_if_not_exists(id=COSMOS_DATABASE)
    orders_container = database.create_container_if_not_exists(
        id="orders", partition_key=PartitionKey(path="/restaurant")
    )
    drivers_container = database.create_container_if_not_exists(
        id="drivers", partition_key=PartitionKey(path="/id")
    )

    yield
    servicebus_client.close()


app = FastAPI(
    title="QuickBite Driver API",
    description="Drivers choose restaurants, see available orders, and accept them (first driver wins).",
    version="1.0.0",
    lifespan=lifespan,
)


def get_driver(driver_id: str) -> dict:
    """Load a driver's saved profile, or return 404 if they haven't set it up yet."""
    try:
        return drivers_container.read_item(item=driver_id, partition_key=driver_id)
    except CosmosResourceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Driver '{driver_id}' not found. Choose restaurants first with PUT /drivers/{driver_id}/restaurants.",
        )


# --- Endpoints ---------------------------------------------------------------


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.put("/drivers/{driver_id}/restaurants")
def choose_restaurants(driver_id: str, body: DriverRestaurants) -> dict:
    """Step 1: a driver chooses which restaurants they deliver for (saved in Cosmos DB)."""
    driver = {
        "id": driver_id,
        "restaurants": sorted(set(body.restaurants)),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    drivers_container.upsert_item(driver)
    return driver


@app.get("/drivers/{driver_id}")
def get_driver_profile(driver_id: str) -> dict:
    """See a driver's saved restaurants."""
    driver = get_driver(driver_id)
    return {"id": driver["id"], "restaurants": driver["restaurants"]}


@app.get("/drivers/{driver_id}/available-orders")
def available_orders(driver_id: str) -> dict:
    """Step 2: see waiting orders at the driver's restaurants.

    Uses PEEK: reads messages without locking or removing them,
    so every driver can see the same list.
    """
    driver = get_driver(driver_id)
    orders = []

    for restaurant in driver["restaurants"]:
        with servicebus_client.get_subscription_receiver(
            topic_name=restaurant, subscription_name=DRIVERS_SUBSCRIPTION
        ) as receiver:
            for message in receiver.peek_messages(max_message_count=20):
                orders.append(json.loads(str(message)))

    return {"driver_id": driver_id, "count": len(orders), "orders": orders}


@app.post("/drivers/{driver_id}/accept-next")
def accept_next_order(driver_id: str) -> dict:
    """Step 3: accept the next waiting order at one of the driver's restaurants.

    RECEIVE (peek-lock) locks the message to this driver only. Other drivers
    can't receive it while it's locked. COMPLETE removes it for good, so the
    first driver to accept wins.
    """
    driver = get_driver(driver_id)

    for restaurant in driver["restaurants"]:
        with servicebus_client.get_subscription_receiver(
            topic_name=restaurant, subscription_name=DRIVERS_SUBSCRIPTION
        ) as receiver:
            messages = receiver.receive_messages(max_message_count=1, max_wait_time=2)
            if not messages:
                continue  # nothing waiting here, try the next restaurant

            message = messages[0]
            order = json.loads(str(message))
            order.update(
                {
                    "id": order["order_id"],
                    "status": "accepted",
                    "driver_id": driver_id,
                    "accepted_at": datetime.now(timezone.utc).isoformat(),
                }
            )

            try:
                orders_container.upsert_item(order)
            except Exception as exc:
                # Couldn't save: release the lock so another driver can take it.
                receiver.abandon_message(message)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Could not accept the order right now. Please try again.",
                ) from exc

            # Saved: remove the order from the subscription. Nobody else can get it now.
            receiver.complete_message(message)
            return order

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No orders are waiting at your restaurants right now.",
    )