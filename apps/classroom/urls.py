from django.urls import path

from .views import (
    LiveKitWebhookView,
    LiveKitAdmissionView,
    RecordingPlaybackView,
    ParticipantMuteView,
    SessionEndView,
    SessionListCreateView,
    SessionNotesView,
    SessionParticipantsView,
    SessionRecordingView,
    SessionStartView,
    SessionStateView,
    SessionTokenView,
    classroom_page,
)

app_name = 'classroom'

urlpatterns = [
    path('sessions/<int:pk>/room/', classroom_page, name='session-room'),
    path('sessions/', SessionListCreateView.as_view(), name='session-list'),
    path('sessions/<int:pk>/', SessionStateView.as_view(), name='session-state'),
    path('sessions/<int:pk>/start/', SessionStartView.as_view(), name='session-start'),
    path('sessions/<int:pk>/end/', SessionEndView.as_view(), name='session-end'),
    path('sessions/<int:pk>/token/', SessionTokenView.as_view(), name='session-token'),
    path('sessions/<int:pk>/participants/', SessionParticipantsView.as_view(), name='session-participants'),
    path('sessions/<int:pk>/participants/<int:user_id>/mute/', ParticipantMuteView.as_view(), name='participant-mute'),
    path('sessions/<int:pk>/notes/', SessionNotesView.as_view(), name='session-notes'),
    path('sessions/<int:pk>/recording/', SessionRecordingView.as_view(), name='session-recording'),
    path('recordings/<int:recording_id>/play/', RecordingPlaybackView.as_view(), name='recording-playback'),
    path('webhooks/livekit/', LiveKitWebhookView.as_view(), name='livekit-webhook'),
    path('internal/livekit-admission/', LiveKitAdmissionView.as_view(), name='livekit-admission'),
]
