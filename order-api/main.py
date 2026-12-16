"""QuickBite Order API: customers place orders, published to the restaurant's Service Bus topic."""

import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from azure.servicebus import ServiceBusClient, ServiceBusMessage
from azure.servicebus.exceptions import MessagingEntityNotFoundError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

SERVICEBUS_CONNECTION_STRING = os.getenv(
    "SERVICEBUS_CONNECTION_STRING",
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;",
)

servicebus_client = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global servicebus_client
    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)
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
        created_at=datetime.now(timezone.utc).isoformat(),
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