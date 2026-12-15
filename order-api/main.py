"""QuickBite Order API - customers place orders, which are published to Service Bus."""

import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal, get_args

from azure.servicebus import ServiceBusClient, ServiceBusMessage
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

# --- Configuration -----------------------------------------------------------

# The restaurants we support. Each one has its own Service Bus topic with the same name.
RestaurantName = Literal["pizza-palace", "burger-barn", "sushi-spot"]
RESTAURANTS = list(get_args(RestaurantName))

# Read the connection string from an environment variable.
# The default value points to the local Service Bus emulator (this is not a secret).
SERVICEBUS_CONNECTION_STRING = os.getenv(
    "SERVICEBUS_CONNECTION_STRING",
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;",
)

# --- Data models -------------------------------------------------------------


class OrderItem(BaseModel):
    name: str = Field(min_length=1, examples=["Margherita"])
    quantity: int = Field(gt=0, le=20, examples=[2])


class OrderRequest(BaseModel):
    """What the customer sends."""

    restaurant: RestaurantName
    customer_name: str = Field(min_length=1, examples=["Sara"])
    delivery_address: str = Field(min_length=1, examples=["12 King Fahd Rd, Riyadh"])
    items: list[OrderItem] = Field(min_length=1)


class Order(OrderRequest):
    """The full order, after the API adds an ID, a status and a timestamp."""

    order_id: str
    status: str
    created_at: datetime


# --- App setup ---------------------------------------------------------------

servicebus_client: ServiceBusClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create one Service Bus client when the app starts, and close it when the app stops."""
    global servicebus_client
    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)
    yield
    servicebus_client.close()


app = FastAPI(
    title="QuickBite Order API",
    description="Customers place orders. Each order is published to its restaurant's Service Bus topic.",
    version="1.0.0",
    lifespan=lifespan,
)

# --- Endpoints ---------------------------------------------------------------


@app.get("/health")
def health() -> dict:
    """Simple health check (used later by Docker and Azure Container Apps)."""
    return {"status": "ok"}


@app.get("/restaurants")
def list_restaurants() -> dict:
    """List the restaurants customers can order from."""
    return {"restaurants": RESTAURANTS}


@app.post("/orders", status_code=status.HTTP_202_ACCEPTED, response_model=Order)
def place_order(request: OrderRequest) -> Order:
    """Place an order and publish it to the restaurant's Service Bus topic."""
    order = Order(
        **request.model_dump(),
        order_id=str(uuid.uuid4()),
        status="placed",
        created_at=datetime.now(timezone.utc),
    )

    message = ServiceBusMessage(
        order.model_dump_json(),
        content_type="application/json",
        message_id=order.order_id,
        subject="OrderPlaced",
    )

    try:
        with servicebus_client.get_topic_sender(topic_name=order.restaurant) as sender:
            sender.send_messages(message)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not send the order right now. Please try again.",
        ) from exc

    return order