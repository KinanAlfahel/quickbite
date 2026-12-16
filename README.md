# 🍔 QuickBite — Event-Driven Food Delivery API on Azure Services

QuickBite is a small food-delivery backend built to practise **Azure messaging and serverless patterns** end to end.
Customers place orders, every order is published to **Azure Service Bus**, an **Azure Function** archives it to **Cosmos DB**, and drivers compete to accept it.

Everything runs **locally at zero cost** using the official Azure emulators in Docker. The APIs are packaged as container images, ready for **Azure Container Apps**.

## 🏗️ Architecture

```mermaid
flowchart LR
    C[📱 Customer app] -->|POST /orders| OA[Order API<br/>FastAPI container]
    OA -->|publish| T{{Service Bus topic<br/>one per restaurant}}
    T --> SD[drivers<br/>subscription]
    T --> SA[archive<br/>subscription]
    SA -->|trigger| F[Azure Function<br/>archive]
    F -->|create_item| DB[(Cosmos DB<br/>orders)]
    D[📱 Driver app] -->|accept-next| DA[Driver API<br/>FastAPI container]
    SD -->|peek-lock receive| DA
    DA -->|status = accepted| DB
```

## ☁️ Azure services used

| Service | How QuickBite uses it |
|---|---|
| **Azure Service Bus** | One **topic per restaurant**, each with two **subscriptions** (`drivers`, `archive`) for fan-out |
| **Azure Functions** (Python v2) | Service Bus topic trigger that archives every order into Cosmos DB |
| **Azure Cosmos DB** (NoSQL) | Stores orders (partition key `/restaurant`) and driver preferences (partition key `/id`) |
| **Azure Container Apps** (target) | Order API and Driver API are Docker images ready to deploy as container apps |
| **Azurite** | Local Azure Storage, required by the Functions host |

## 🍽️ Restaurants

Each restaurant is a Service Bus **topic**: `pizza-palace`, `burger-barn`, `sushi-spot`.

## 🧠 Key design decisions

- **Topic per restaurant + two subscriptions:** every order is copied to both `drivers` and `archive`, so archiving and delivery never block each other.
- **Competing consumers:** drivers receive in **peek-lock** mode, so only the **first driver** to accept gets the order. The message is then **completed**, or **abandoned** if saving fails.
- **Expiry and dead-lettering:** orders live for **1 hour** (TTL). Unclaimed orders move to the **dead-letter queue** instead of being lost.
- **Idempotent, race-safe archiving:** the Function uses `create_item` and ignores "already exists", so it never overwrites an order a driver has already accepted.
- **Zero cost:** official emulators for Service Bus and Cosmos DB, plus Azurite, all in Docker Compose.

## 📁 Project structure

```
quickbite/
├── infra/
│   ├── docker-compose.yml        # emulators + both APIs
│   ├── servicebus-config.json    # topics & subscriptions
│   └── .env.example              # copy to .env (never committed)
├── order-api/                    # customers place orders → Service Bus
│   ├── main.py
│   ├── peek_messages.py          # helper: view messages & dead-letter queues
│   ├── Dockerfile
│   └── requirements.txt
├── driver-api/                   # drivers choose restaurants & accept orders
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── functions/                    # Azure Function: archive orders to Cosmos DB
│   ├── function_app.py
│   ├── host.json
│   ├── local.settings.example.json
│   └── requirements.txt
├── mobile-app/                   # React Native (Expo) app for customers & drivers
│   ├── App.js
│   ├── api.js                    # calls Order API & Driver API
│   ├── config.js                 # set your PC's IP here
│   └── screens/
│       ├── CustomerScreen.js
│       └── DriverScreen.js
├── docs/images/                  # screenshots
└── README.md
```

## 🛠️ Tech stack

Python 3.11 · FastAPI · Uvicorn · azure-servicebus · azure-cosmos · Azure Functions Python v2 · Docker Compose · React Native · Expo

## ▶️ Run locally

**Prerequisites:** Docker Desktop (WSL2), Python 3.11, Azure Functions Core Tools v4.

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
| cosmosdb-emulator | http://localhost:1234 (Data Explorer) |
| servicebus-emulator | localhost:5672 |
| mssql | internal (used by Service Bus emulator) |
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

### 3. Stop everything
```powershell
cd infra
docker compose down
```

## 🚀 Try it: one order, end to end

1. **Driver picks restaurants:** `PUT /drivers/omar/restaurants` (port 8001)
   ```json
   { "restaurants": ["burger-barn"] }
   ```
2. **Customer places an order:** `POST /orders` (port 8000), which returns **202**
   ```json
   {
     "restaurant": "burger-barn",
     "customer_name": "Khalid",
     "delivery_address": "King Fahd Road, Riyadh",
     "items": [{ "name": "Double Burger", "quantity": 2 }]
   }
   ```
3. **Function archives it:** the `func start` log shows `Archived order ... for burger-barn`.
4. **Driver sees it:** `GET /drivers/omar/available-orders`
5. **Driver accepts it:** `POST /drivers/omar/accept-next` returns `"status": "accepted"`. A second driver gets **404**, because the first driver won.
6. **Check Cosmos DB:** open the Data Explorer → `quickbite` → `orders`. The order shows `"status": "accepted"`.

## 📱 Mobile app (React Native + Expo)

The QuickBite app is the user interface for the whole system. It runs on a real Android phone and calls the Order API and Driver API over Wi-Fi.

| Customer places an order | Driver sees waiting orders | First driver wins |
|---|---|---|
| <img src="docs/images/mobile-customer.jpeg" width="230"> | <img src="docs/images/mobile-driver-orders.jpeg" width="230"> | <img src="docs/images/mobile-driver-accepted.jpeg" width="230"> |

**Features**
- **Customer:** choose a restaurant, add items, place an order (published to that restaurant's Service Bus topic)
- **Driver:** choose restaurants (saved in Cosmos DB), see waiting orders (peek), accept the next order (peek-lock, competing consumers)

### Run the app
1. Install **Node.js LTS** on your PC and **Expo Go** on your Android phone (same Wi-Fi as the PC).
2. Find your PC's Wi-Fi IPv4 address with `ipconfig` and put it in `mobile-app/config.js` (`PC_IP`).
3. Allow ports **8000, 8001, 8082** in Windows Firewall (Private network).
4. Start the app:
   ```powershell
   cd mobile-app
   npm install
   $env:REACT_NATIVE_PACKAGER_HOSTNAME="YOUR_PC_IP"
   npx expo start --port 8082
   ```
5. Scan the QR code with **Expo Go**.

> Port 8082 is used because the Cosmos DB emulator already uses 8081.

## 📡 API reference

**Order API (port 8000)**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/restaurants` | List restaurants |
| POST | `/orders` | Place an order and publish it to the restaurant's topic |

**Driver API (port 8001)**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| PUT | `/drivers/{driver_id}/restaurants` | Choose the restaurants a driver works for |
| GET | `/drivers/{driver_id}` | Get a driver's restaurants |
| GET | `/drivers/{driver_id}/available-orders` | Peek waiting orders (doesn't remove them) |
| POST | `/drivers/{driver_id}/accept-next` | Accept the next order (competing consumers) |

## 🔐 Secrets

`infra/.env` and `functions/local.settings.json` are **never committed**. Only the `*.example` files are in the repo. The keys in the examples are the public, well-known **emulator** keys.

## 📄 License

MIT