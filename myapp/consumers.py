import json
from channels.generic.websocket import AsyncWebsocketConsumer

# 1. Caretaker Consumer (Flutter App)
class CaretakerConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.caretaker_id = self.scope['url_route']['kwargs']['caretaker_id']
        self.group_name = f'caretaker_{self.caretaker_id}'
        # Also join a routing group so the Python client can find this specific caretaker
        self.webrtc_group = f'webrtc_caretaker_{self.caretaker_id}' 

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.channel_layer.group_add(self.webrtc_group, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)
        await self.channel_layer.group_discard(self.webrtc_group, self.channel_name)

    # ------------------
    # OUTBOUND (To Flutter)
    # ------------------
    async def new_patient_request(self, event):
        """Notification triggered by Django Views"""
        await self.send(text_data=json.dumps({
            'type': 'new_request',
            'message': event['message']
        }))
        
    async def webrtc_signal(self, event):
        """WebRTC SDP/ICE payloads relayed from Python Face Node"""
        await self.send(text_data=json.dumps({
            'type': 'webrtc_signal',
            'payload': event['payload']
        }))

    # ------------------
    # INBOUND (From Flutter)
    # ------------------
    async def receive(self, text_data):
        """Flutter sends WebRTC Answers/ICE candidates back to Python"""
        data = json.loads(text_data)
        if data.get('type') == 'webrtc_signal':
            # Relay this signal down to the Python video provider node
            patient_id = data.get('patient_id') # Flutter tells us which patient camera it wants
            if patient_id:
                node_group = f'webrtc_node_{patient_id}'
                await self.channel_layer.group_send(
                    node_group,
                    {
                        'type': 'webrtc_signal',
                        'payload': data['payload'],
                        'caretaker_channel_name': self.channel_name # Tell node where to reply
                    }
                )


# 2. Video Node Consumer (Python Face Tracking Script)
class VideoNodeConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # The python script connects as a "node" for a specific patient
        self.patient_id = self.scope['url_route']['kwargs']['patient_id']
        self.node_group = f'webrtc_node_{self.patient_id}'

        await self.channel_layer.group_add(self.node_group, self.channel_name)
        await self.accept()
        print(f"Video Node {self.patient_id} connected for WebRTC Signaling")

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.node_group, self.channel_name)

    # ------------------
    # INBOUND (From Python)
    # ------------------
    async def receive(self, text_data):
        data = json.loads(text_data)
        if data.get('type') == 'webrtc_signal':
            # Python sends its SDP Offer/ICE back to the specific caretaker who requested it
            target_caretaker = data.get('target_caretaker_channel')
            if target_caretaker:
                await self.channel_layer.send(
                    target_caretaker,
                    {
                        'type': 'webrtc_signal',
                        'payload': data['payload']
                    }
                )

    # ------------------
    # OUTBOUND (To Python)
    # ------------------
    async def webrtc_signal(self, event):
        """Relay SDP Answers/ICE from Flutter to Python"""
        await self.send(text_data=json.dumps({
            'source_caretaker': event.get('caretaker_channel_name'),
            'payload': event['payload']
        }))
