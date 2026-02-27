from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'ws/caretaker/(?P<caretaker_id>\w+)/$', consumers.CaretakerConsumer.as_asgi()),
    re_path(r'ws/node/(?P<patient_id>\w+)/$', consumers.VideoNodeConsumer.as_asgi()),
]
