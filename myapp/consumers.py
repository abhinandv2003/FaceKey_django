import json
from channels.generic.websocket import AsyncWebsocketConsumer

class CaretakerConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.caretaker_id = self.scope['url_route']['kwargs']['caretaker_id']
        self.group_name = f'caretaker_{self.caretaker_id}'

        # Join room group
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        # Leave room group
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    # Receive message from room group
    async def new_patient_request(self, event):
        message = event['message']

        # Send message to WebSocket
        await self.send(text_data=json.dumps({
            'type': 'new_request',
            'message': message
        }))
