# QuickBite on Azure (Bicep)

`main.bicep` describes how QuickBite would run on Azure. It is **validated in CI but not deployed**: deploying it would create billable resources.

## What it defines

| Resource | Purpose |
|---|---|
| Service Bus (Standard) | One topic per restaurant with `drivers` and `archive` subscriptions; `archive` auto-forwards to the `orders-archive` queue |
| Cosmos DB (serverless) | Database `quickbite` with `orders` (`/restaurant`), `drivers` and `restaurants` (`/id`) |
| Container Apps environment | Hosts the apps, sends logs to Log Analytics |
| 3 API container apps | Order, Driver and Management APIs; public HTTPS; scale 0–5 on concurrent HTTP requests |
| Archive worker container app | The Azure Function in a container, scaled by **KEDA** |
| Storage account | Required by the Azure Functions host |

## KEDA autoscaling

The archive worker uses a KEDA `azure-servicebus` scale rule on the `orders-archive` queue:

- **0 replicas** when the queue is empty (scale to zero)
- **1 replica per 5 waiting messages** (`messageCount: '5'`), for example 35 messages → 7 replicas
- **10 replicas** at most

Azure Container Apps runs KEDA for you: the scale rule in Bicep becomes a KEDA scaler.

## Validate (free, no Azure login)

```powershell
bicep lint infra/azure/main.bicep
bicep build infra/azure/main.bicep --stdout | Out-Null
```

## For production

- Use **managed identity** with Azure RBAC instead of connection strings and keys
- Keep remaining secrets in **Azure Key Vault**
- Push images to **Azure Container Registry**
- Deploy with `az deployment group create` from a pipeline