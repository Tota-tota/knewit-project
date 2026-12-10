from django.urls import path

from .consumers import LessonNotesConsumer


websocket_urlpatterns = [
    path('ws/classroom/<int:session_id>/notes/', LessonNotesConsumer.as_asgi()),
]
