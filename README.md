# 🍔 QuickBite — Event-Driven Food Delivery Platform on Azure Services

[![CI](https://github.com/KinanAlfahel/quickbite/actions/workflows/ci.yml/badge.svg)](https://github.com/KinanAlfahel/quickbite/actions/workflows/ci.yml)
![Unit tests](https://img.shields.io/badge/unit%20tests-67-brightgreen)
![Python](https://img.shields.io/badge/python-3.11-blue)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

This is my personal project. I built it to learn event-driven integration on Azure by making a whole system work from end to end, from the phone to the database.

QuickBite is a fictional food delivery company. Customers order food in a mobile app. Each order goes to its restaurant's queue, and the drivers for that restaurant see it. The first driver to accept the order gets it, and the customer gets a notification. Every order is also saved in a database, where managers follow it and see reports. When no driver takes an order within one hour, it moves to a dead-letter queue. A manager can then send it again, or cancel it and the customer is told.

Every Azure service runs as an emulator in Docker on one computer, so the project costs nothing to run.

## 🏗️ Architecture

```mermaid
flowchart LR
    CA[📱 Customer app] -->|POST /orders| OA[Order API]
    OA -->|publish| T{{Service Bus topic<br/>one per restaurant}}
    T --> SD[drivers<br/>subscription]
    T --> SA[archive<br/>subscription]
    SA -->|auto-forward| Q[[orders-archive<br/>queue]]
    Q -->|trigger| F[archive_orders<br/>Function]
    F -->|create_item| DB[(Cosmos DB)]
    DRA[📱 Driver app] -->|accept-next| DA[Driver API]
    SD -->|peek-lock| DA
    DA -->|status = accepted| DB
    DA -->|OrderAccepted| EG{{Event Grid topic<br/>quickbite-events}}
    MG[📱 Manage tab 🔒] --> MA[Management API]
    MA <-->|restaurants, drivers,<br/>orders, reports| DB
    MA -->|RestaurantCreated| EG
    EG -->|push| NC[notify_customer<br/>Function]
    EG -->|push| AL[audit_log<br/>Function]
    NC -->|notification| DB
    CA -->|GET notifications| OA
```

## ☁️ Azure services used

| Service | How QuickBite uses it |
|---|---|
| **Azure Service Bus** | One **topic per restaurant** with `drivers` and `archive` subscriptions (fan-out); **auto-forwarding** from every `archive` subscription into one `orders-archive` **queue**; **TTL** and **dead-lettering** |
| **Azure Event Grid** | Topic `quickbite-events` for things that happened: `OrderAccepted`, `OrderCancelled` and `RestaurantCreated` are **pushed** to two Event Grid-triggered Functions (customer notifications + audit log) |
| **Azure Functions** (Python v2) | A **Service Bus queue trigger** archives orders; two **Event Grid triggers** write customer notifications and an audit log |
| **Azure Cosmos DB** (NoSQL) | Containers `orders` (partition key `/restaurant`), `drivers` and `restaurants` (partition key `/id`) |
| **Azure Container Apps** (target) | The 3 APIs and the archive worker are defined in [Bicep](infra/azure/main.bicep) with **KEDA** autoscaling (Service Bus queue length, scale to zero); validated in CI, not deployed |
| **Azurite** | Local Azure Storage, required by the Functions host |

## 🧠 Key design decisions

- **Topic per restaurant + two subscriptions:** every order is copied to `drivers` and `archive`, so delivery and archiving never block each other.
- **Auto-forwarding to one archive queue:** each `archive` subscription forwards into `orders-archive`, so **one Function** serves every restaurant, and new restaurants need **no code changes**.
- **Competing consumers:** drivers receive in **peek-lock** mode, so the **first driver** to accept wins. The message is **completed**, or **abandoned** if saving fails.
- **Expiry and dead-lettering:** orders live for **1 hour** (TTL). Unclaimed orders move to the **dead-letter queue** and show as `expired` in reports.
- **Service Bus as the source of truth:** the Order API sends to the restaurant's topic. An unknown or not-yet-active restaurant returns **404**, not a crash.
- **Dynamic restaurants:** the Management API saves a new restaurant in Cosmos DB and writes its topic into the emulator config. After a Service Bus restart, it becomes **active automatically**.
- **Idempotent, race-safe archiving:** the Function uses `create_item` and ignores "already exists", so it never overwrites an order a driver has already accepted.
- **Zero cost:** official emulators for Service Bus and Cosmos DB, plus Azurite, all in Docker Compose.
- **Service Bus for work, Event Grid for facts:** an order must be handled by exactly one driver (Service Bus, competing consumers); "order accepted" is a fact that any number of subscribers can react to (Event Grid, push fan-out). New reactions are added as subscribers without changing the publisher.
- **Publishing never breaks the main action:** if Event Grid is unavailable, the order is still accepted and a warning is logged.
- **Idempotent subscribers:** a notification is stored under the Event Grid event id, so a redelivered event (Event Grid delivers at least once) is stored only once.
- **Dead-letter handling:** managers see orders in each restaurant's dead-letter queue with the reason (for example `TTLExpiredException`) and either **resubmit** them (a new copy goes back to the topic, and only then is the dead-letter message completed, so nothing is lost) or **cancel** them (the order is marked cancelled and an `OrderCancelled` event notifies the customer).
- **Drivers can pick a specific order:** the Driver API receives the waiting messages in peek-lock mode, completes the chosen one and abandons the rest straight away. The first driver still wins; a driver who is too late gets 409.

## 📱 Mobile app (React Native + Expo)

The QuickBite app is the user interface for the whole system. It runs on a real Android phone and calls the three APIs over Wi-Fi.

| Customer places an order | Driver sees waiting orders | First driver wins |
|---|---|---|
| <img src="docs/images/mobile-customer.jpeg" width="230"> | <img src="docs/images/mobile-driver-orders.jpeg" width="230"> | <img src="docs/images/mobile-driver-accepted.jpeg" width="230"> |

| Manage: restaurants | Manage: orders | Manage: reports |
|---|---|---|
| <img src="docs/images/mobile-manage-restaurants.jpeg" width="230"> | <img src="docs/images/mobile-manage-orders.jpeg" width="230"> | <img src="docs/images/mobile-manage-reports.jpeg" width="230"> |

**👤 Customer:** enter your name, choose a restaurant (loaded live from Cosmos DB), place an order, and see **"My orders"**: only *your* orders, with their status and notifications such as *"Your order was accepted. Driver: sami 🛵"*.

**🛵 Driver:** choose restaurants; **Load** shows the waiting orders right away (peek); **accept a specific order** or simply the next one (peek-lock, competing consumers).

**🛠️ Manage (Microsoft Entra ID sign-in or PIN):**
- **Drivers:** list, add, and edit a driver's restaurants
- **Restaurants:** add (creates a new Service Bus topic), edit name, emoji and menu, see ✅ active / ⏳ waiting-for-restart status
- **Orders:** filter by restaurant and status (`waiting`, `accepted`, `expired`, `cancelled`), print a receipt, print or share the list as PDF
- **Dead letters:** orders in the dead-letter queue with the reason; **🔁 Resubmit** to drivers or **🚫 Cancel** (the customer is notified)
- **Reports:** totals, acceptance rate, average time to accept, orders per restaurant, driver ranking, top items, plus print or share as PDF

### Run the app
1. Install **Node.js LTS** on your PC and **Expo Go** on your Android phone (same Wi-Fi as the PC).
2. Allow ports **8000, 8001, 8002, 8082** in Windows Firewall (Private network).
3. Start the app (the script finds your PC's Wi-Fi IP by itself):
   ```powershell
   cd mobile-app
   npm install
   .\start.ps1
   ```
4. Scan the QR code with **Expo Go**.

> Port 8082 is used because the Cosmos DB emulator already uses 8081.


## 📁 Project structure

```
quickbite/
├── infra/
│   ├── docker-compose.yml        # emulators + 3 APIs
│   ├── servicebus-config.json    # topics, subscriptions, orders-archive queue
│   └── .env.example              # copy to .env (never committed)
├── order-api/                    # customers place orders → Service Bus
├── driver-api/                   # drivers choose restaurants & accept orders
├── management-api/               # restaurants, drivers, orders, reports (PIN)
├── functions/                    # Azure Function: orders-archive queue → Cosmos DB
├── mobile-app/                   # React Native (Expo) app
│   ├── App.js                    # tabs: Customer, Driver, Manage
│   ├── api.js                    # calls the 3 APIs
│   ├── config.js                 # set your PC's IP here
│   ├── useRestaurants.js         # loads restaurants from the Management API
│   └── screens/
│       ├── CustomerScreen.js
│       ├── DriverScreen.js
│       ├── ManagementScreen.js
│       └── management/           # drivers, restaurants, orders, reports, PDF
├── docs/images/                  # screenshots
└── README.md
```

## 🛠️ Tech stack

Python 3.11 · FastAPI · Uvicorn · azure-servicebus · azure-cosmos · Azure Functions Python v2 · Docker Compose · React Native · Expo · expo-print · pytest · Ruff · GitHub Actions


## ▶️ Run locally

**Prerequisites:** Docker Desktop (WSL2), Python 3.11, Azure Functions Core Tools v4, Node.js LTS, Expo Go on an Android phone.
| eventgrid-emulator | localhost:6500 (community Event Grid emulator) |

### 1. Start the emulators and APIs
```powershell
cd infra
copy .env.example .env
docker compose up -d --build
docker compose ps
```

| Container | URL |
|---|---|
| order-api | http://localhost:8000/docs |
| driver-api | http://localhost:8001/docs |
| management-api | http://localhost:8002/docs (admin PIN from `.env`) |
| cosmosdb-emulator | http://localhost:1234 (Data Explorer) |
| servicebus-emulator | localhost:5672 |
| mssql | internal (used by the Service Bus emulator) |
| azurite | localhost:10000-10002 |

### 2. Start the Azure Function
```powershell
cd functions
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy local.settings.example.json local.settings.json
func start
```

### 3. Start the mobile app
1. Put your PC's Wi-Fi IPv4 address (from `ipconfig`) in `mobile-app/config.js`.
2. Allow ports **8000, 8001, 8002, 8082** in Windows Firewall (Private network).
3. Run:
   ```powershell
   cd mobile-app
   npm install
   $env:REACT_NATIVE_PACKAGER_HOSTNAME="YOUR_PC_IP"
   npx expo start --port 8082
   ```
4. Scan the QR code with **Expo Go**.

> Port 8082 is used because the Cosmos DB emulator already uses 8081.

### Demo data (optional)
After the emulators start (they don't keep data between restarts), add demo restaurants, drivers and sample orders with one command:
```powershell
.\scripts\seed-demo-data.ps1 -WithOrders
```

### 4. Stop everything
```powershell
cd infra
docker compose down
```

## 📡 API reference

**Order API (port 8000)**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/orders` | Place an order and publish it to the restaurant's topic (404 if the restaurant isn't active) |
| GET | `/orders/{order_id}/notifications` | Notifications for an order (written by the Event Grid subscriber) |
| GET | `/customers/{customer_name}/orders` | A customer's own orders, newest first, with status (waiting / accepted / expired) and notifications |

**Driver API (port 8001)**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| PUT | `/drivers/{driver_id}/restaurants` | Choose the restaurants a driver works for |
| GET | `/drivers/{driver_id}` | Get a driver's restaurants |
| GET | `/drivers/{driver_id}/available-orders` | Peek waiting orders (doesn't remove them) |
| POST | `/drivers/{driver_id}/accept-next` | Accept the next order (competing consumers) |
| POST | `/drivers/{driver_id}/accept/{restaurant}/{order_id}` | Accept one specific order (409 if another driver was faster) |

**Management API (port 8002)**: `/admin/*` endpoints need the `X-Admin-Pin` header

| Method | Endpoint | Description |
|---|---|---|
| GET | `/restaurants` | Active restaurants with menus (public, used by the app) |
| POST | `/admin/login` | Check the admin PIN |
| GET / POST | `/admin/restaurants` | List restaurants (with status) / add a restaurant (creates its topic) |
| PUT | `/admin/restaurants/{id}/menu` | Update a menu |
| GET / POST | `/admin/drivers` | List / add drivers |
| GET | `/admin/orders` | Orders, filtered by `restaurant`, `status`, `driver_id` |
| GET | `/admin/reports/summary` | Totals, acceptance rate, per restaurant, per driver, top items |
| PUT | `/admin/drivers/{driver_id}` | Change a driver's restaurants |
| PUT | `/admin/restaurants/{id}` | Change a restaurant's name, emoji and menu (the id = topic name stays) |
| GET | `/admin/dead-letters` | Orders in the restaurants' dead-letter queues, with the reason (peek only) |
| POST | `/admin/dead-letters/{restaurant}/{sequence_number}/resubmit` | Send a dead-lettered order back to the drivers |
| POST | `/admin/dead-letters/{restaurant}/{sequence_number}/cancel` | Cancel it and notify the customer (Event Grid) |

## 🧪 Tests & CI

**67 unit tests** run on every push with **GitHub Actions**. They use fake Service Bus and Cosmos DB objects, so no Docker is needed.

| Service | Tests | What they prove |
|---|---|---|
| Order API | 19 | Orders go to the right topic with the right metadata; new restaurants work once their topic exists; unknown → 404; bad input → 422; Service Bus down → 503; notifications for an order, oldest first, from one partition |
| Driver API | 17 | Peek doesn't remove messages; **first driver wins**; completed messages disappear; a Cosmos failure **abandons** the message back to other drivers; non-live topics are skipped; publishes OrderAccepted; Event Grid being down doesn't break accepting |
| Management API | 30 | PIN protection; new restaurants are written to the Service Bus config with auto-forwarding and become active after restart; drivers; order statuses (waiting / accepted / expired); report figures; publishes RestaurantCreated |
| Function | 11 | Archiving; **never overwrites** an accepted order; idempotent on redelivery; broken messages raise so Service Bus retries and dead-letters them; one reused Cosmos connection; Event Grid subscribers: notification written, other types ignored, redelivery stored once, audit log |


**The CI pipeline** (`.github/workflows/ci.yml`), for each push:
- **Ruff** lint for all Python code (rules in `ruff.toml`)
- Import checks and **pytest** for the 3 APIs and the Function
- **Docker image builds** for the 3 APIs
- **Expo bundle** of the mobile app (catches broken imports and syntax errors)

**Run the tests locally** (example for the Order API):
```powershell
cd order-api
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -v
```
## 🔐 Security

- `infra/.env` and `functions/local.settings.json` are **never committed**. Only the `*.example` files are in the repo. The keys in them are the public, well-known **emulator** keys.
- The management screen uses a **simple admin PIN** for this local demo.

## 🗺️ Roadmap

- Replace the PIN with **Microsoft Entra ID** sign-in, and keep secrets in **Azure Key Vault** with **Managed Identity**
- Deploy the Bicep template with managed identity and Azure Container Registry
- OpenTelemetry tracing across all services
- Installable Android APK

## 📄 License

MIT