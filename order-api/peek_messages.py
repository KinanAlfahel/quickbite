"""Dev helper: peek (read without removing) messages in a restaurant's subscriptions.

Usage:  python peek_messages.py pizza-palace
"""

import sys

from azure.servicebus import ServiceBusClient

CONNECTION_STRING = (
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;"
)

restaurant = sys.argv[1] if len(sys.argv) > 1 else "pizza-palace"

with ServiceBusClient.from_connection_string(CONNECTION_STRING) as client:
    for subscription in ("drivers", "archive"):
        with client.get_subscription_receiver(
            topic_name=restaurant, subscription_name=subscription
        ) as receiver:
            messages = receiver.peek_messages(max_message_count=10)
            print(f"\n{restaurant} / {subscription}: {len(messages)} message(s)")
            for message in messages:
                print("  ", str(message))
