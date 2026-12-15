# QuickBite 🍕🍔🍣

A food delivery backend built with **Azure services**, designed to run fully **locally** using official emulators.

Customers place orders for a restaurant. Drivers choose the restaurants they deliver for, see available orders, and the **first driver to accept an order gets it**.

> 🚧 Work in progress — being built step by step.

## Architecture

```mermaid
flowchart LR
    C[Customer] -->|POST order| OA[Order API<br/>FastAPI container]
    OA -->|publish| T[(Service Bus<br/>topic per restaurant)]
    T -->|drivers subscription| DA[Driver API<br/>FastAPI container]
    D[Driver] -->|see / accept orders| DA
    T -->|archive subscription| F[Function App<br/>Service Bus trigger]
    F -->|save| DB[(Cosmos DB)]
```

## Azure services used

| Service | Role in QuickBite | Local equivalent |
|---|---|---|
| Azure Container Apps | Hosts the Order API and Driver API | Docker containers |
| Azure Service Bus | One topic per restaurant, with `drivers` and `archive` subscriptions | Service Bus emulator |
| Azure Functions | Saves every order to Cosmos DB | Azure Functions Core Tools |
| Azure Cosmos DB | Stores orders | Cosmos DB emulator |
| Azure Storage | Required by the Functions runtime | Azurite |

## Restaurants

- `pizza-palace`
- `burger-barn`
- `sushi-spot`

## Project structure

```
quickbite/
├── order-api/    # Customers place orders
├── driver-api/   # Drivers see and accept orders
├── functions/    # Saves orders to Cosmos DB
└── infra/        # Docker Compose + emulator configuration
```

## Tech stack

Python 3.11 · FastAPI · Azure Functions (Python) · Docker · Azure SDK for Python