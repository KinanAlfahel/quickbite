"""QuickBite Order API: customers place orders, published to the restaurant's Service Bus topic."""

import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone

from azure.cosmos import CosmosClient, PartitionKey
from azure.servicebus import ServiceBusClient, ServiceBusMessage
from azure.servicebus.exceptions import MessagingEntityNotFoundError
from fastapi import FastAPI, HTTPException, Query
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

servicebus_client = None
notifications_container = None
orders_container = None
ORDER_TTL = timedelta(hours=1)  # same as the Service Bus message time-to-live


@asynccontextmanager
async def lifespan(app: FastAPI):
    global servicebus_client, notifications_container, orders_container
    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)
    cosmos = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY, enable_endpoint_discovery=False)
    database = cosmos.create_database_if_not_exists(COSMOS_DATABASE)
    notifications_container = database.create_container_if_not_exists(
        id="notifications", partition_key=PartitionKey(path="/order_id")
    )
    orders_container = database.create_container_if_not_exists(
        id="orders", partition_key=PartitionKey(path="/restaurant")
    )
    yield
    servicebus_client.close()

app = FastAPI(title="QuickBite Order API", version="2.0.0", lifespan=lifespan)


class OrderItem(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    quantity: int = Field(gt=0, le=20)


class OrderRequest(BaseModel):
    restaurant: str = Field(
        pattern=r"^[a-z0-9-]{3,50}$",
        description="Restaurant id = its Service Bus topic name, e.g. pizza-palace",
    )
    customer_name: str = Field(min_length=1, max_length=80)
    delivery_address: str = Field(min_length=1, max_length=200)
    items: list[OrderItem] = Field(min_length=1)


class Order(OrderRequest):
    order_id: str
    status: str
    created_at: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/orders", status_code=202, response_model=Order)
def place_order(request: OrderRequest):
    order = Order(
        **request.model_dump(),
        order_id=str(uuid.uuid4()),
        status="placed",
        created_at=datetime.now(UTC).isoformat(),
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
    except MessagingEntityNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Restaurant '{order.restaurant}' is not taking orders (unknown, or waiting for a Service Bus restart).",
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Could not send the order to Service Bus. Please try again.")
    return order



@app.get("/orders/{order_id}/notifications")
def order_notifications(order_id: str):
    """What happened to my order? Written by the Event Grid subscriber Function (notify_customer)."""
    items = notifications_container.query_items(
        query="SELECT c.type, c.message, c.created_at FROM c WHERE c.order_id = @order_id",
        parameters=[{"name": "@order_id", "value": order_id}],
        partition_key=order_id,  # reads one partition only: fast and cheap
    )
    return sorted(items, key=lambda n: n.get("created_at", ""))



def customer_status(order: dict) -> str:
    """waiting / accepted / expired (a 'placed' order older than the 1-hour TTL went to the dead-letter queue)."""
    if order.get("status") == "accepted":
        return "accepted"
    if order.get("status") == "cancelled":
        return "cancelled"

    try:
        placed = datetime.fromisoformat(str(order.get("resubmitted_at") or order.get("created_at")).replace("Z", "+00:00"))
    except ValueError:
        return "waiting"
    if placed.tzinfo is None:
        placed = placed.replace(tzinfo=timezone.utc)
    return "expired" if datetime.now(timezone.utc) - placed > ORDER_TTL else "waiting"


@app.get("/customers/{customer_name}/orders")
def customer_orders(customer_name: str, limit: int = Query(default=10, ge=1, le=50)):
    """My orders: this customer's orders, newest first, with status and notifications."""
    items = orders_container.query_items(
        query="SELECT * FROM c WHERE c.customer_name = @name",
        parameters=[{"name": "@name", "value": customer_name.strip()}],
        enable_cross_partition_query=True,  # orders are partitioned by restaurant
    )
    newest_first = sorted(items, key=lambda o: o.get("created_at", ""), reverse=True)[:limit]
    return [
        {
            "order_id": o["order_id"],
            "restaurant": o["restaurant"],
            "items": o.get("items", []),
            "status": customer_status(o),
            "driver_id": o.get("driver_id"),
            "created_at": o.get("created_at"),
            "notifications": order_notifications(o["order_id"]),
        }
        for o in newest_first
    ]
