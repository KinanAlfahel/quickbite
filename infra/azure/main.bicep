// QuickBite on Azure - infrastructure as code.
// VALIDATED ONLY (bicep lint / build). NOT deployed: deploying would create billable resources.

targetScope = 'resourceGroup'

@description('Azure region for all resources')
param location string = resourceGroup().location

@description('Short prefix for resource names')
@minLength(3)
@maxLength(12)
param prefix string = 'quickbite'

@description('Container registry that holds the QuickBite images')
param imageRegistry string = 'ghcr.io/kinanalfahel'

@description('Image tag to deploy')
param imageTag string = 'latest'

@description('Restaurants: one Service Bus topic each')
param restaurants array = [
  'pizza-palace'
  'burger-barn'
  'sushi-spot'
]

@description('Application (client) ID of the "QuickBite API" app registration in Entra ID')
param entraApiClientId string = ''

var suffix = uniqueString(resourceGroup().id)
var archiveQueueName = 'orders-archive'
var apis = [
  'order-api'
  'driver-api'
  'management-api'
]
var cosmosContainers = [
  { name: 'orders', partitionKey: '/restaurant' }
  { name: 'drivers', partitionKey: '/id' }
  { name: 'restaurants', partitionKey: '/id' }
]

// ---------- Monitoring ----------

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs-${suffix}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// ---------- Service Bus: topic per restaurant + auto-forwarding to one archive queue ----------

resource serviceBus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: '${prefix}-sb-${suffix}'
  location: location
  sku: {
    name: 'Standard' // topics and auto-forwarding need Standard
    tier: 'Standard'
  }
}

resource serviceBusRootKey 'Microsoft.ServiceBus/namespaces/authorizationRules@2022-10-01-preview' existing = {
  parent: serviceBus
  name: 'RootManageSharedAccessKey'
}

resource archiveQueue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: serviceBus
  name: archiveQueueName
  properties: {
    defaultMessageTimeToLive: 'PT1H'
    deadLetteringOnMessageExpiration: true
    lockDuration: 'PT1M'
    maxDeliveryCount: 5
  }
}

resource topics 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = [for restaurant in restaurants: {
  parent: serviceBus
  name: restaurant
  properties: {
    defaultMessageTimeToLive: 'PT1H'
  }
}]

resource driversSubscriptions 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for (restaurant, i) in restaurants: {
  parent: topics[i]
  name: 'drivers'
  properties: {
    lockDuration: 'PT1M'
    maxDeliveryCount: 5
    deadLetteringOnMessageExpiration: true
  }
}]

resource archiveSubscriptions 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for (restaurant, i) in restaurants: {
  parent: topics[i]
  name: 'archive'
  properties: {
    forwardTo: archiveQueue.name // every restaurant feeds the same archive queue
    maxDeliveryCount: 5
  }
}]

// ---------- Cosmos DB (serverless) ----------

resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: '${prefix}-cosmos-${suffix}'
  location: location
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    locations: [
      { locationName: location, failoverPriority: 0 }
    ]
    capabilities: [
      { name: 'EnableServerless' }
    ]
  }
}

resource cosmosDatabase 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmos
  name: 'quickbite'
  properties: {
    resource: { id: 'quickbite' }
  }
}

resource cosmosContainerResources 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = [for container in cosmosContainers: {
  parent: cosmosDatabase
  name: container.name
  properties: {
    resource: {
      id: container.name
      partitionKey: {
        paths: [ container.partitionKey ]
        kind: 'Hash'
      }
    }
  }
}]

// ---------- Storage (required by the Azure Functions host) ----------

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: take('${prefix}st${suffix}', 24)
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
  }
}

// ---------- Secrets shared by the container apps ----------

var secrets = [
  { name: 'servicebus-connection', value: serviceBusRootKey.listKeys().primaryConnectionString }
  { name: 'cosmos-key', value: cosmos.listKeys().primaryMasterKey }
  { name: 'storage-connection', value: 'DefaultEndpointsProtocol=https;AccountName=${storage.name};AccountKey=${storage.listKeys().keys[0].value};EndpointSuffix=${environment().suffixes.storage}' }
]

var commonEnv = [
  { name: 'SERVICEBUS_CONNECTION_STRING', secretRef: 'servicebus-connection' }
  { name: 'COSMOS_ENDPOINT', value: cosmos.properties.documentEndpoint }
  { name: 'COSMOS_KEY', secretRef: 'cosmos-key' }
  { name: 'COSMOS_DATABASE', value: 'quickbite' }
]

// ---------- Azure Container Apps ----------

resource containerAppsEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

// The 3 APIs: public HTTPS, scale 0-5 on concurrent HTTP requests
resource apiApps 'Microsoft.App/containerApps@2024-03-01' = [for api in apis: {
  name: '${prefix}-${api}'
  location: location
  properties: {
managedEnvironmentId: containerAppsEnv.id 
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
      }
      secrets: secrets
    }
    template: {
      containers: [
        {
          name: api
          image: '${imageRegistry}/quickbite-${api}:${imageTag}'
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: concat(commonEnv, [
            { name: 'AUTH_MODE', value: 'entra' }
            { name: 'ENTRA_TENANT_ID', value: tenant().tenantId }
            { name: 'ENTRA_API_CLIENT_ID', value: entraApiClientId }
          ])
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 5
        rules: [
          {
            name: 'http-requests'
            http: {
              metadata: { concurrentRequests: '50' }
            }
          }
        ]
      }
    }
  }
}]

// The archive worker (the Azure Function in a container): KEDA scales it on the archive queue
resource archiveWorker 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-archive-worker'
  location: location
  properties: {
managedEnvironmentId: containerAppsEnv.id
    configuration: {
      secrets: secrets
    }
    template: {
      containers: [
        {
          name: 'archive-worker'
          image: '${imageRegistry}/quickbite-functions:${imageTag}'
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: concat(commonEnv, [
            { name: 'ServiceBusConnection', secretRef: 'servicebus-connection' }
            { name: 'AzureWebJobsStorage', secretRef: 'storage-connection' }
            { name: 'COSMOS_CONTAINER', value: 'orders' }
          ])
        }
      ]
      scale: {
        minReplicas: 0 // scale to zero: no messages = no replicas = no cost
        maxReplicas: 10
        rules: [
          {
            name: 'orders-archive-queue'
            custom: {
              type: 'azure-servicebus' // a KEDA scaler
              metadata: {
                queueName: archiveQueue.name
                namespace: serviceBus.name
                messageCount: '5' // 1 replica per 5 waiting messages
              }
              auth: [
                { secretRef: 'servicebus-connection', triggerParameter: 'connection' }
              ]
            }
          }
        ]
      }
    }
  }
}

// ---------- Outputs (no secrets) ----------

output apiUrls array = [for (api, i) in apis: 'https://${apiApps[i].properties.configuration.ingress.fqdn}']
output serviceBusNamespace string = serviceBus.name
output cosmosEndpoint string = cosmos.properties.documentEndpoint
