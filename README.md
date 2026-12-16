# 🍔 QuickBite — Event-Driven Food Delivery Platform on Azure Services

QuickBite is a food-delivery platform built to practise **Azure messaging and serverless patterns** end to end, with a **React Native mobile app** as its interface.

Customers place orders, every order is published to **Azure Service Bus**, an **Azure Function** archives it to **Cosmos DB**, drivers compete to accept it, and managers handle restaurants, drivers, orders and reports from a PIN-protected management screen.

Everything runs **locally at zero cost** using the official Azure emulators in Docker. The three APIs are packaged as container images, ready for **Azure Container Apps**.

## 🏗️ Architecture

```mermaid
flowchart LR
    CA[📱 Customer app] -->|POST /orders| OA[Order API]
    OA -->|publish| T{{Service Bus topic<br/>one per restaurant}}
    T --> SD[drivers<br/>subscription]
    T --> SA[archive<br/>subscription]
    SA -->|auto-forward| Q[[orders-archive<br/>queue]]
    Q -->|trigger| F[Azure Function]
    F -->|create_item| DB[(Cosmos DB)]
    DRA[📱 Driver app] -->|accept-next| DA[Driver API]
    SD -->|peek-lock| DA
    DA -->|status = accepted| DB
    MG[📱 Manage tab 🔒] --> MA[Management API]
    MA <-->|restaurants, drivers,<br/>orders, reports| DB
    MA -->|new restaurant topic| CFG[servicebus-config.json]
    CFG -.->|Service Bus restart| T
```

## ☁️ Azure services used

| Service | How QuickBite uses it |
|---|---|
| **Azure Service Bus** | One **topic per restaurant** with `drivers` and `archive` subscriptions (fan-out); **auto-forwarding** from every `archive` subscription into one `orders-archive` **queue**; **TTL** and **dead-lettering** |
| **Azure Functions** (Python v2) | One **Service Bus queue trigger** archives orders from all restaurants into Cosmos DB |
| **Azure Cosmos DB** (NoSQL) | Containers `orders` (partition key `/restaurant`), `drivers` and `restaurants` (partition key `/id`) |
| **Azure Container Apps** (target) | Order API, Driver API and Management API are Docker images ready to deploy as container apps |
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

## 📱 Mobile app (React Native + Expo)

The QuickBite app is the user interface for the whole system. It runs on a real Android phone and calls the three APIs over Wi-Fi.

| Customer places an order | Driver sees waiting orders | First driver wins |
|---|---|---|
| <img src="docs/images/mobile-customer.jpeg" width="230"> | <img src="docs/images/mobile-driver-orders.jpeg" width="230"> | <img src="docs/images/mobile-driver-accepted.jpeg" width="230"> |

| Manage: restaurants | Manage: orders | Manage: reports |
|---|---|---|
| <img src="docs/images/mobile-manage-restaurants.jpeg" width="230"> | <img src="docs/images/mobile-manage-orders.jpeg" width="230"> | <img src="docs/images/mobile-manage-reports.jpeg" width="230"> |

**👤 Customer:** choose a restaurant (loaded live from Cosmos DB), add items, place an order.

**🛵 Driver:** choose restaurants, see waiting orders (peek), accept the next order (peek-lock, competing consumers).

**🛠️ Manage (PIN-protected):**
- **Drivers:** list all drivers, add a new driver
- **Restaurants:** add a restaurant (it becomes a new Service Bus topic), edit menus, see ✅ active / ⏳ waiting-for-restart status
- **Orders:** filter by restaurant and status (`waiting`, `accepted`, `expired`), print a receipt, print or share the list as PDF
- **Reports:** totals, acceptance rate, average time to accept, orders per restaurant, driver ranking, top items, plus print or share as PDF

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

Python 3.11 · FastAPI · Uvicorn · azure-servicebus · azure-cosmos · Azure Functions Python v2 · Docker Compose · React Native · Expo · expo-print

## ▶️ Run locally

**Prerequisites:** Docker Desktop (WSL2), Python 3.11, Azure Functions Core Tools v4, Node.js LTS, Expo Go on an Android phone.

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

**Driver API (port 8001)**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| PUT | `/drivers/{driver_id}/restaurants` | Choose the restaurants a driver works for |
| GET | `/drivers/{driver_id}` | Get a driver's restaurants |
| GET | `/drivers/{driver_id}/available-orders` | Peek waiting orders (doesn't remove them) |
| POST | `/drivers/{driver_id}/accept-next` | Accept the next order (competing consumers) |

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

## 🔐 Security

- `infra/.env` and `functions/local.settings.json` are **never committed**. Only the `*.example` files are in the repo. The keys in them are the public, well-known **emulator** keys.
- The management screen uses a **simple admin PIN** for this local demo.

## 🗺️ Roadmap

- Automated tests (pytest) and GitHub Actions CI
- Replace the PIN with **Microsoft Entra ID** sign-in, and keep secrets in **Azure Key Vault** with **Managed Identity**
- Infrastructure as Code (Bicep), including KEDA autoscaling on Azure Container Apps
- OpenTelemetry tracing across all services
- Installable Android APK

## 📄 License

MIT