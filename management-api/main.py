"""QuickBite Management API: admin features (restaurants, drivers, orders, reports)."""

import json
import logging
import os
import re
import secrets
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import jwt
from azure.core.credentials import AzureKeyCredential
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError
from azure.eventgrid import EventGridEvent, EventGridPublisherClient
from azure.servicebus import ServiceBusClient, ServiceBusMessage, ServiceBusSubQueue
from azure.servicebus.exceptions import ServiceBusError
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

# ---------- Settings (from environment variables, with local defaults) ----------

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
ADMIN_PIN = os.getenv("ADMIN_PIN", "1234")
AUTH_MODE = os.getenv("AUTH_MODE", "pin").lower()  # "pin" (local demo) or "entra" (Microsoft Entra ID)
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID", "")
ENTRA_API_CLIENT_ID = os.getenv("ENTRA_API_CLIENT_ID", "")
MANAGER_ROLE = "QuickBite.Manager"
SERVICEBUS_CONFIG_PATH = os.getenv("SERVICEBUS_CONFIG_PATH", "../infra/servicebus-config.json")
ARCHIVE_QUEUE = "orders-archive"
EVENTGRID_ENDPOINT = os.getenv("EVENTGRID_ENDPOINT", "")  # empty = don't publish events
EVENTGRID_KEY = os.getenv("EVENTGRID_KEY", "local-dev")

logger = logging.getLogger("management-api")
_eventgrid_client = None


def publish_event(event_type: str, subject: str, data: dict) -> None:
    """Announce something that HAPPENED. Never breaks the request."""
    global _eventgrid_client
    if not EVENTGRID_ENDPOINT:
        return
    try:
        if _eventgrid_client is None:
            _eventgrid_client = EventGridPublisherClient(EVENTGRID_ENDPOINT, AzureKeyCredential(EVENTGRID_KEY))
        _eventgrid_client.send(EventGridEvent(event_type=event_type, subject=subject, data=data, data_version="1.0"))
    except Exception:
        logger.warning("Could not publish %s for %s", event_type, subject, exc_info=True)
DEFAULT_RESTAURANTS = [
    {"id": "pizza-palace", "name": "Pizza Palace", "emoji": "🍕", "menu": ["Margherita", "Pepperoni", "Veggie Supreme"]},
    {"id": "burger-barn", "name": "Burger Barn", "emoji": "🍔", "menu": ["Classic Burger", "Double Burger", "Fries"]},
    {"id": "sushi-spot", "name": "Sushi Spot", "emoji": "🍣", "menu": ["Salmon Roll", "Tuna Nigiri", "Miso Soup"]},
]

containers = {}
servicebus_client = None


def now():
    return datetime.now(UTC).isoformat()


def clean(item):
    """Remove Cosmos DB system fields (_rid, _etag, ...) before returning data."""
    return {k: v for k, v in item.items() if not k.startswith("_")}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global servicebus_client

    if AUTH_MODE == "entra" and not (ENTRA_TENANT_ID and ENTRA_API_CLIENT_ID):
        raise RuntimeError("AUTH_MODE=entra needs ENTRA_TENANT_ID and ENTRA_API_CLIENT_ID")

    cosmos = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY, enable_endpoint_discovery=False)
    database = cosmos.create_database_if_not_exists(COSMOS_DATABASE)
    containers["restaurants"] = database.create_container_if_not_exists(id="restaurants", partition_key=PartitionKey(path="/id"))
    containers["drivers"] = database.create_container_if_not_exists(id="drivers", partition_key=PartitionKey(path="/id"))
    containers["orders"] = database.create_container_if_not_exists(id="orders", partition_key=PartitionKey(path="/restaurant"))

    # Seed the 3 original restaurants (only if they don't exist yet)
    for restaurant in DEFAULT_RESTAURANTS:
        try:
            containers["restaurants"].create_item({**restaurant, "status": "active", "created_at": now()})
        except CosmosResourceExistsError:
            pass

    servicebus_client = ServiceBusClient.from_connection_string(SERVICEBUS_CONNECTION_STRING)
    yield
    servicebus_client.close()


app = FastAPI(title="QuickBite Management API", version="1.0.0", lifespan=lifespan)


# ---------- Security: simple PIN (to be replaced by Entra ID later) ----------

def require_pin(x_admin_pin: str = Header(default="")):
    if not secrets.compare_digest(x_admin_pin.encode(), ADMIN_PIN.encode()):
        raise HTTPException(status_code=401, detail="Wrong admin PIN.")



# ---------- Security: Microsoft Entra ID (AUTH_MODE=entra) ----------

_jwks_client = None


def jwks_client():
    """Downloads (and caches) the public keys Microsoft uses to sign tokens for your tenant."""
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(
            f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/discovery/v2.0/keys", cache_keys=True
        )
    return _jwks_client


def verify_entra_token(authorization: str) -> dict:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in with Microsoft first.", headers={"WWW-Authenticate": "Bearer"})
    token = authorization[7:].strip()

    try:
        signing_key = jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=[ENTRA_API_CLIENT_ID, f"api://{ENTRA_API_CLIENT_ID}"],  # v2 and v1 token formats
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as error:
        raise HTTPException(status_code=401, detail=f"Invalid token: {error}")

    allowed_issuers = {
        f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}/v2.0",  # v2 tokens
        f"https://sts.windows.net/{ENTRA_TENANT_ID}/",  # v1 tokens
    }
    if claims.get("iss") not in allowed_issuers:
        raise HTTPException(status_code=401, detail="Token was not issued by the QuickBite tenant.")

    if MANAGER_ROLE not in claims.get("roles", []):
        raise HTTPException(status_code=403, detail="You are signed in, but you don't have the QuickBite Manager role.")

    return {
        "name": claims.get("name"),
        "username": claims.get("preferred_username") or claims.get("upn"),
        "auth": "entra",
    }


def require_admin(x_admin_pin: str = Header(default=""), authorization: str = Header(default="")) -> dict:
    """One guard for all /admin endpoints.

    AUTH_MODE=entra -> Microsoft Entra ID token only
    AUTH_MODE=pin   -> admin PIN only
    AUTH_MODE=both  -> a Microsoft token if one is sent, otherwise the PIN
    """
    if AUTH_MODE == "entra" or (AUTH_MODE == "both" and authorization):
        return verify_entra_token(authorization)
    require_pin(x_admin_pin)
    return {"name": "Admin (PIN)", "username": None, "auth": "pin"}# ---------- Models ----------

class RestaurantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    emoji: str = Field(default="🍽️", max_length=8)
    menu: list[str] = Field(min_length=1, max_length=30)


class MenuUpdate(BaseModel):
    menu: list[str] = Field(min_length=1, max_length=30)


class DriverCreate(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]{2,30}$", description="lowercase name, e.g. fahad")
    restaurants: list[str] = Field(min_length=1)


# ---------- Helpers ----------

def slugify(name: str) -> str:
    """'Shawarma House' -> 'shawarma-house' (used as the Service Bus topic name)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def clean_menu(menu: list[str]) -> list[str]:
    items = [m.strip() for m in menu if m.strip()]
    if not items:
        raise HTTPException(status_code=422, detail="The menu needs at least one item.")
    return list(dict.fromkeys(items))  # remove duplicates, keep order


def subscription_settings(forward_to: str = "") -> dict:
    return {
        "DeadLetteringOnMessageExpiration": True,
        "DefaultMessageTimeToLive": "PT1H",
        "LockDuration": "PT1M",
        "MaxDeliveryCount": 5,
        "ForwardDeadLetteredMessagesTo": "",
        "ForwardTo": forward_to,
        "RequiresSession": False,
    }


def add_topic_to_config(topic: str) -> bool:
    """Write a new restaurant topic into servicebus-config.json. Active after a Service Bus restart."""
    with open(SERVICEBUS_CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    namespace = config["UserConfig"]["Namespaces"][0]
    if any(t["Name"] == topic for t in namespace["Topics"]):
        return False
    namespace["Topics"].append({
        "Name": topic,
        "Properties": {
            "DefaultMessageTimeToLive": "PT1H",
            "DuplicateDetectionHistoryTimeWindow": "PT20S",
            "RequiresDuplicateDetection": False,
        },
        "Subscriptions": [
            {"Name": "drivers", "Properties": subscription_settings(), "Rules": []},
            {"Name": "archive", "Properties": subscription_settings(forward_to=ARCHIVE_QUEUE), "Rules": []},
        ],
    })
    with open(SERVICEBUS_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return True


def topic_is_live(topic: str) -> bool:
    """True if the topic exists in Service Bus right now (i.e. Service Bus was restarted)."""
    try:
        with servicebus_client.get_subscription_receiver(topic_name=topic, subscription_name="drivers") as receiver:
            receiver.peek_messages(max_message_count=1)
        return True
    except ServiceBusError:
        return False


def all_restaurants() -> list[dict]:
    """All restaurants; 'pending-restart' ones become 'active' once their topic exists."""
    restaurants = []
    for item in containers["restaurants"].read_all_items():
        if item.get("status") == "pending-restart" and topic_is_live(item["id"]):
            item["status"] = "active"
            item["activated_at"] = now()
            containers["restaurants"].upsert_item(item)
        restaurants.append(clean(item))
    return sorted(restaurants, key=lambda r: r["name"])


# ---------- Public endpoints (used by the app and other services) ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/restaurants")
def list_active_restaurants():
    return [
        {k: r[k] for k in ("id", "name", "emoji", "menu")}
        for r in all_restaurants()
        if r["status"] == "active"
    ]


# ---------- Admin endpoints (need the X-Admin-Pin header) ----------

@app.post("/admin/login", dependencies=[Depends(require_admin)])
def login():
    return {"ok": True}



@app.get("/admin/me")
def me(user: dict = Depends(require_admin)):
    """Who is signed in? (used by the app to show the manager's name)"""
    return user


@app.get("/admin/restaurants", dependencies=[Depends(require_admin)])
def admin_list_restaurants():
    return all_restaurants()


@app.post("/admin/restaurants", status_code=201, dependencies=[Depends(require_admin)])
def create_restaurant(body: RestaurantCreate):
    restaurant_id = slugify(body.name)
    if len(restaurant_id) < 3:
        raise HTTPException(status_code=422, detail="Restaurant name is too short.")

    restaurant = {
        "id": restaurant_id,
        "name": body.name.strip(),
        "emoji": body.emoji.strip() or "🍽️",
        "menu": clean_menu(body.menu),
        "status": "pending-restart",
        "created_at": now(),
    }
    try:
        containers["restaurants"].create_item(restaurant)
    except CosmosResourceExistsError:
        raise HTTPException(status_code=409, detail=f"Restaurant '{restaurant_id}' already exists.")

    try:
        add_topic_to_config(restaurant_id)
    except Exception as error:
        containers["restaurants"].delete_item(restaurant_id, partition_key=restaurant_id)
        raise HTTPException(status_code=500, detail=f"Could not update Service Bus config: {error}")
    publish_event(
        "QuickBite.RestaurantCreated",
        subject=f"restaurants/{restaurant_id}",
        data={"restaurant_id": restaurant_id, "name": restaurant["name"], "menu_items": len(restaurant["menu"])},
    )
    return {
        **restaurant,
        "message": "Saved. Restart Service Bus to activate it: docker compose restart servicebus",
    }


@app.put("/admin/restaurants/{restaurant_id}/menu", dependencies=[Depends(require_admin)])
def update_menu(restaurant_id: str, body: MenuUpdate):
    matches = [r for r in containers["restaurants"].read_all_items() if r["id"] == restaurant_id]
    if not matches:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    restaurant = matches[0]
    restaurant["menu"] = clean_menu(body.menu)
    restaurant["updated_at"] = now()
    containers["restaurants"].upsert_item(restaurant)
    return clean(restaurant)


@app.get("/admin/drivers", dependencies=[Depends(require_admin)])
def list_drivers():
    drivers = [clean(d) for d in containers["drivers"].read_all_items()]
    return sorted(drivers, key=lambda d: d["id"])


@app.post("/admin/drivers", status_code=201, dependencies=[Depends(require_admin)])
def create_driver(body: DriverCreate):
    known = {r["id"] for r in containers["restaurants"].read_all_items()}
    unknown = [r for r in body.restaurants if r not in known]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown restaurant(s): {', '.join(unknown)}")

    driver = {"id": body.id, "restaurants": sorted(set(body.restaurants)), "updated_at": now()}
    try:
        containers["drivers"].create_item(driver)
    except CosmosResourceExistsError:
        raise HTTPException(status_code=409, detail=f"Driver '{body.id}' already exists.")
    return driver



# ---------- Orders & reports ----------

ORDER_TTL = timedelta(hours=1)  # same as the Service Bus message time-to-live
STATUSES = ("waiting", "accepted", "expired", "cancelled")

def parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def with_live_status(order: dict) -> dict:
    """'placed' -> 'waiting', or 'expired' if older than the 1-hour TTL (moved to the dead-letter queue)."""
    order = clean(order)
    if order.get("status") == "placed":
        created = parse_time(order.get("resubmitted_at") or order.get("created_at"))  # a resubmit restarts the clock
        expired = created is not None and datetime.now(UTC) - created > ORDER_TTL
        order["status"] = "expired" if expired else "waiting"
    return order


def load_orders(restaurant: str | None = None) -> list[dict]:
    query = "SELECT * FROM c"
    parameters = []
    if restaurant:
        query += " WHERE c.restaurant = @restaurant"
        parameters.append({"name": "@restaurant", "value": restaurant})
    items = containers["orders"].query_items(
        query=query, parameters=parameters, enable_cross_partition_query=True
    )
    return [with_live_status(order) for order in items]


@app.get("/admin/orders", dependencies=[Depends(require_admin)])
def list_orders(
    restaurant: str | None = None,
    status: str | None = Query(default=None, pattern="^(waiting|accepted|expired|cancelled)$"),
    driver_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    orders = load_orders(restaurant)
    if status:
        orders = [o for o in orders if o["status"] == status]
    if driver_id:
        orders = [o for o in orders if o.get("driver_id") == driver_id]
    orders.sort(key=lambda o: o.get("created_at") or "", reverse=True)  # newest first
    return orders[:limit]


@app.get("/admin/reports/summary", dependencies=[Depends(require_admin)])
def report_summary():
    orders = load_orders()
    names = {r["id"]: f'{r.get("emoji", "")} {r["name"]}'.strip() for r in containers["restaurants"].read_all_items()}

    by_status = Counter(o["status"] for o in orders)

    by_restaurant = {}
    for o in orders:
        row = by_restaurant.setdefault(o["restaurant"], {
            "restaurant": o["restaurant"],
            "name": names.get(o["restaurant"], o["restaurant"]),
            "total": 0, "waiting": 0, "accepted": 0, "expired": 0,
        })
        row["total"] += 1
        row[o["status"]] = row.get(o["status"], 0) + 1

    by_driver = Counter(o["driver_id"] for o in orders if o["status"] == "accepted" and o.get("driver_id"))

    items = Counter()
    for o in orders:
        for item in o.get("items", []):
            items[item["name"]] += item.get("quantity", 0)

    minutes_to_accept = []
    for o in orders:
        created, accepted = parse_time(o.get("created_at")), parse_time(o.get("accepted_at"))
        if created and accepted:
            minutes_to_accept.append((accepted - created).total_seconds() / 60)

    total = len(orders)
    return {
        "generated_at": now(),
        "total_orders": total,
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "acceptance_rate_percent": round(100 * by_status.get("accepted", 0) / total, 1) if total else 0,
        "avg_minutes_to_accept": round(sum(minutes_to_accept) / len(minutes_to_accept), 1) if minutes_to_accept else None,
        "by_restaurant": sorted(by_restaurant.values(), key=lambda r: r["total"], reverse=True),
        "by_driver": [{"driver_id": d, "accepted": n} for d, n in by_driver.most_common()],
        "top_items": [{"name": n, "quantity": q} for n, q in items.most_common(5)],
    }



# ---------- Edit drivers and restaurants ----------


class DriverUpdate(BaseModel):
    restaurants: list[str] = Field(min_length=1)


class RestaurantUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    emoji: str = Field(default="🍽️", max_length=8)
    menu: list[str] = Field(min_length=1, max_length=30)


@app.put("/admin/drivers/{driver_id}", dependencies=[Depends(require_admin)])
def update_driver(driver_id: str, body: DriverUpdate):
    matches = [d for d in containers["drivers"].read_all_items() if d["id"] == driver_id]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Driver '{driver_id}' not found.")

    known = {r["id"] for r in containers["restaurants"].read_all_items()}
    unknown = [r for r in body.restaurants if r not in known]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown restaurant(s): {', '.join(unknown)}")

    driver = matches[0]
    driver["restaurants"] = sorted(set(body.restaurants))
    driver["updated_at"] = now()
    containers["drivers"].upsert_item(driver)
    return clean(driver)


@app.put("/admin/restaurants/{restaurant_id}", dependencies=[Depends(require_admin)])
def update_restaurant(restaurant_id: str, body: RestaurantUpdate):
    """Change name, emoji and menu. The id stays: it is the Service Bus topic name."""
    matches = [r for r in containers["restaurants"].read_all_items() if r["id"] == restaurant_id]
    if not matches:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    restaurant = matches[0]
    restaurant["name"] = body.name.strip()
    restaurant["emoji"] = body.emoji.strip() or "🍽️"
    restaurant["menu"] = clean_menu(body.menu)
    restaurant["updated_at"] = now()
    containers["restaurants"].upsert_item(restaurant)
    return clean(restaurant)


# ---------- Dead-letter handling ----------

DEAD_LETTER_REASONS = {
    "TTLExpiredException": "Expired: no driver took it within 1 hour",
    "MaxDeliveryCountExceeded": "Failed 5 times while being processed",
}


@app.get("/admin/dead-letters", dependencies=[Depends(require_admin)])
def list_dead_letters():
    """Orders that Service Bus moved to a restaurant's dead-letter queue (PEEK only: nothing is removed)."""
    result = []
    for restaurant in all_restaurants():
        if restaurant["status"] != "active":
            continue
        try:
            with servicebus_client.get_subscription_receiver(
                topic_name=restaurant["id"],
                subscription_name="drivers",
                sub_queue=ServiceBusSubQueue.DEAD_LETTER,
            ) as dead_letter_queue:
                for message in dead_letter_queue.peek_messages(max_message_count=50):
                    try:
                        order = json.loads(str(message))
                    except ValueError:
                        order = {"raw": str(message)}
                    result.append({
                        "restaurant": restaurant["id"],
                        "sequence_number": message.sequence_number,
                        "reason": message.dead_letter_reason,
                        "reason_text": DEAD_LETTER_REASONS.get(message.dead_letter_reason, message.dead_letter_reason),
                        "description": message.dead_letter_error_description,
                        "enqueued_at": message.enqueued_time_utc.isoformat() if message.enqueued_time_utc else None,
                        "order": order,
                    })
        except ServiceBusError:
            continue  # topic not live yet
    return sorted(result, key=lambda d: d["enqueued_at"] or "")


def handle_dead_letter(restaurant_id: str, sequence_number: int, action) -> dict:
    """Find ONE dead-lettered message, run `action(order)`, and only then remove it from the DLQ."""
    with servicebus_client.get_subscription_receiver(
        topic_name=restaurant_id,
        subscription_name="drivers",
        sub_queue=ServiceBusSubQueue.DEAD_LETTER,
    ) as dead_letter_queue:
        messages = dead_letter_queue.receive_messages(max_message_count=50, max_wait_time=3)
        target = next((m for m in messages if m.sequence_number == sequence_number), None)
        for message in messages:
            if message is not target:
                dead_letter_queue.abandon_message(message)  # not the one we want: leave it in the DLQ
        if target is None:
            raise HTTPException(status_code=404, detail="That message is no longer in the dead-letter queue.")

        order = json.loads(str(target))
        action(order)  # if this fails, the message stays safely in the DLQ
        dead_letter_queue.complete_message(target)
    return order


def update_archived_order(order_id: str, restaurant_id: str, fields: dict) -> None:
    try:
        document = containers["orders"].read_item(item=order_id, partition_key=restaurant_id)
    except CosmosResourceNotFoundError:
        return  # not archived (yet): nothing to update
    document.update(fields)
    containers["orders"].upsert_item(document)


@app.post("/admin/dead-letters/{restaurant_id}/{sequence_number}/resubmit", dependencies=[Depends(require_admin)])
def resubmit_dead_letter(restaurant_id: str, sequence_number: int):
    """Give the order a second chance: a new copy goes back to the topic, so drivers see it again."""

    def send_again(order):
        order["resubmitted_at"] = now()
        with servicebus_client.get_topic_sender(topic_name=restaurant_id) as sender:
            sender.send_messages(ServiceBusMessage(
                json.dumps(order),
                content_type="application/json",
                message_id=order["order_id"],
                subject="OrderPlaced",
                application_properties={"resubmitted": "true"},
            ))

    order = handle_dead_letter(restaurant_id, sequence_number, send_again)
    update_archived_order(order["order_id"], restaurant_id, {"resubmitted_at": order["resubmitted_at"]})
    return {"resubmitted": True, "order_id": order["order_id"], "restaurant": restaurant_id}


@app.post("/admin/dead-letters/{restaurant_id}/{sequence_number}/cancel", dependencies=[Depends(require_admin)])
def cancel_dead_letter(restaurant_id: str, sequence_number: int):
    """Give up on the order: remove it from the DLQ, mark it cancelled and tell the customer (Event Grid)."""
    reason = "no driver was available"
    order = handle_dead_letter(restaurant_id, sequence_number, lambda order: None)
    cancelled_at = now()
    update_archived_order(order["order_id"], restaurant_id, {
        "status": "cancelled",
        "cancelled_at": cancelled_at,
        "cancel_reason": reason,
    })
    publish_event(
        "QuickBite.OrderCancelled",
        subject=f"orders/{order['order_id']}",
        data={
            "order_id": order["order_id"],
            "restaurant": restaurant_id,
            "customer_name": order.get("customer_name"),
            "reason": reason,
            "cancelled_at": cancelled_at,
        },
    )
    return {"cancelled": True, "order_id": order["order_id"], "restaurant": restaurant_id}
