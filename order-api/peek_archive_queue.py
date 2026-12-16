from azure.servicebus import ServiceBusClient

CONNECTION_STRING = (
    "Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;"
    "SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;"
)

with ServiceBusClient.from_connection_string(CONNECTION_STRING) as client:
    with client.get_queue_receiver(queue_name="orders-archive") as receiver:
        messages = receiver.peek_messages(max_message_count=20)
        print(f"\norders-archive queue: {len(messages)} message(s)")
        for message in messages:
            print("  ", str(message))
