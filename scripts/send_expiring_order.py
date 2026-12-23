"""Test helper: sends an order that EXPIRES AFTER 1 MINUTE, so it lands in the dead-letter queue quickly.

Usage (from the quickbite folder):  order-api\\.venv\\Scripts\\python scripts\\send_expiring_order.py pizza-palace
"""

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone

from azure.servicebus import ServiceBusClient, ServiceBusMessage

CONNECTION_STRING = (
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;"
)

restaurant = sys.argv[1] if len(sys.argv) > 1 else "pizza-palace"
order = {
    "order_id": str(uuid.uuid4()),
    "restaurant": restaurant,
    "customer_name": "Test Customer",
    "delivery_address": "Test Street 1",
    "items": [{"name": "Test item", "quantity": 1}],
    "status": "placed",
    "created_at": datetime.now(timezone.utc).isoformat(),
}

with ServiceBusClient.from_connection_string(CONNECTION_STRING) as client:
    with client.get_topic_sender(topic_name=restaurant) as sender:
        sender.send_messages(ServiceBusMessage(
            json.dumps(order),
            content_type="application/json",
            message_id=order["order_id"],
            subject="OrderPlaced",
            time_to_live=timedelta(minutes=1),  # normal orders live 1 hour
        ))

print(f"Sent order {order['order_id']} to {restaurant}. It expires in 1 minute and then moves to the dead-letter queue.")