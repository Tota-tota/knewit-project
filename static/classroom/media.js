(() => {
  const {session, teacher} = document.body.dataset;
  const endpoint = '/api/classroom/sessions/' + session + '/';
  const select = id => document.getElementById(id);
  const connection = select('connection');
  const error = select('media-error');
  const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1];
  const sdk = window.LivekitClient;

  let room;
  let previewTrack;
  let previewVideo;

  async function post(path, data = {}) {
    const response = await fetch(endpoint + path, {
      method: 'POST',
      headers: {
        'X-CSRFToken': csrf ? decodeURIComponent(csrf) : '',
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(data),
    });

    const result = await response.json();

    if (!response.ok) {
      throw new Error(result.detail || 'Не удалось выполнить действие.');
    }

    return result;
  }

  function action(button, handler) {
    button?.addEventListener('click', async () => {
      button.disabled = true;
      error.textContent = '';

      try {
        await handler();
      } catch (failure) {
        error.textContent = failure.message;
      } finally {
        button.disabled = false;
        refreshControls();
      }
    });
  }

  function refreshControls() {
    if (!select('join')) return;

    const connected = room?.state === 'connected';

    select('join').disabled = Boolean(room);

    for (const id of ['mic', 'share', 'leave']) {
      if (select(id)) {
        select(id).disabled =
          !connected && (id !== 'leave' || !room);
      }
    }

    select('mic').textContent =
      room?.localParticipant.isMicrophoneEnabled
        ? 'Выключить микрофон'
        : 'Включить микрофон';

    if (select('share')) {
      select('share').textContent =
        room?.localParticipant.isScreenShareEnabled
          ? 'Остановить показ'
          : 'Показать экран';
    }
  }

  function clearLocalPreview() {
    if (previewTrack && previewVideo) {
      previewTrack.detach(previewVideo);
      previewVideo.remove();
    }

    previewTrack = undefined;
    previewVideo = undefined;

    select('screen').textContent =
      'Ожидание демонстрации экрана';
  }

  async function showLocalPreview(track) {
    if (!track) return;

    if (previewTrack === track && previewVideo?.isConnected) {
      return;
    }

    clearLocalPreview();

    const video = document.createElement('video');

    video.muted = true;
    video.autoplay = true;
    video.playsInline = true;

    video.style.width = '100%';
    video.style.height = '100%';
    video.style.objectFit = 'contain';

    track.attach(video);

    previewTrack = track;
    previewVideo = video;

    select('screen').replaceChildren(video);

    try {
      await video.play();
    } catch (failure) {
      console.warn('Ошибка предпросмотра:', failure);
    }
  }

  function participants() {
    const list = select('participants');

    list.replaceChildren();

    if (!room) return;

    for (const participant of [
      room.localParticipant,
      ...room.remoteParticipants.values()
    ]) {
      const mic = participant.getTrackPublication(
        sdk.Track.Source.Microphone
      );

      const row = document.createElement('li');

      row.textContent =
        (participant.name || participant.identity) +
        (mic && !mic.isMuted
          ? ' · микрофон включён'
          : ' · микрофон выключен');

      if (
        teacher === '1' &&
        !participant.isLocal &&
        mic &&
        !mic.isMuted &&
        /^\d+$/.test(participant.identity)
      ) {
        const button = document.createElement('button');

        button.textContent = 'Отключить микрофон';

        action(button, () =>
          post(
            'participants/' + participant.identity + '/mute/',
            {track_sid: mic.trackSid}
          )
        );

        row.append(' ', button);
      }

      list.append(row);
    }

    refreshControls();
  }

  function disconnected(instance) {
    if (room !== instance) return;

    clearLocalPreview();

    room = undefined;

    select('audio').replaceChildren();

    connection.textContent = 'Отключено';

    participants();
    refreshControls();
  }

  action(select('join'), async () => {
    if (!sdk) {
      throw new Error('Библиотека LiveKit недоступна.');
    }

    const consent = select('recording-consent');

    if (consent && !consent.checked) {
      throw new Error('Подтвердите согласие на запись.');
    }

    connection.textContent = 'Подключение…';

    let instance;

    try {
      const token = await post('token/', {
        recording_consent: consent?.checked === true
      });

      instance = new sdk.Room({
        adaptiveStream: true,
        dynacast: true
      });

      room = instance;

      const events = sdk.RoomEvent;

      for (const event of [
        events.ParticipantConnected,
        events.ParticipantDisconnected,
        events.TrackMuted,
        events.TrackUnmuted,
        events.TrackPublished,
        events.TrackUnpublished,
        events.LocalTrackPublished,
        events.LocalTrackUnpublished
      ]) {
        instance.on(event, participants);
      }

      instance.on(events.Reconnecting, () => {
        connection.textContent = 'Переподключение…';
        refreshControls();
      });

      instance.on(events.Reconnected, () => {
        connection.textContent = 'Подключено';
        participants();

        if (teacher === '1') {
          const publication =
            instance.localParticipant.getTrackPublication(
              sdk.Track.Source.ScreenShare
            );

          if (publication?.track) {
            void showLocalPreview(publication.track);
          }
        }
      });

      instance.on(events.Disconnected, () => {
        disconnected(instance);
      });

      instance.on(events.LocalTrackPublished, publication => {
        if (
          teacher === '1' &&
          publication.source === sdk.Track.Source.ScreenShare &&
          publication.track
        ) {
          void showLocalPreview(publication.track);
        }
      });

      instance.on(events.LocalTrackUnpublished, publication => {
        if (
          teacher === '1' &&
          publication.source === sdk.Track.Source.ScreenShare
        ) {
          clearLocalPreview();
        }
      });

      instance.on(events.TrackSubscribed, track => {
        if (track.source === sdk.Track.Source.ScreenShare) {
          select('screen').replaceChildren(track.attach());
        } else if (track.kind === sdk.Track.Kind.Audio) {
          select('audio').append(track.attach());
        }
      });

      instance.on(events.TrackUnsubscribed, track => {
        for (const node of track.detach()) {
          node.remove();
        }

        if (track.source === sdk.Track.Source.ScreenShare) {
          select('screen').textContent =
            'Ожидание демонстрации экрана';
        }
      });

      await instance.connect(token.url, token.token);

      connection.textContent = 'Подключено';

      participants();

    } catch (failure) {
      if (instance) {
        await instance.disconnect();
      }

      connection.textContent = 'Подключение не удалось';

      throw failure;
    }
  });

  action(select('mic'), () =>
    room.localParticipant.setMicrophoneEnabled(
      !room.localParticipant.isMicrophoneEnabled
    )
  );

  action(select('share'), async () => {
    const participant = room.localParticipant;

    const enabled = !participant.isScreenShareEnabled;

    await participant.setScreenShareEnabled(enabled);

    if (enabled) {
      const publication = participant.getTrackPublication(
        sdk.Track.Source.ScreenShare
      );

      if (publication?.track) {
        await showLocalPreview(publication.track);
      } else {
        console.warn('Локальная видеодорожка не найдена.');
      }
    } else {
      clearLocalPreview();
    }
  });

  action(select('leave'), () => room.disconnect());

  window.addEventListener('pagehide', () => {
    room?.disconnect();
  });

  action(select('start'), async () => {
    await post('start/', {recording: true});

    location.reload();
  });

  action(select('end'), async () => {
    if (!confirm('Завершить занятие?')) return;

    if (
      window.classroomNotesReady &&
      !await window.classroomNotesReady()
    ) {
      throw new Error(
        'Сначала сохраните изменения в блокноте.'
      );
    }

    const result = await post('end/');

    await room?.disconnect();

    if (result.warnings?.length) {
      alert(result.warnings.join('\n'));
    }

    location.reload();
  });

  const labels = {
    pending: 'Ожидает подтверждения',
    recording: 'Идёт запись',
    processing: 'Обработка',
    ready: 'Запись доступна',
    failed: 'Ошибка записи'
  };

  async function recording() {
    try {
      const response = await fetch(
        endpoint + 'recording/',
        {cache: 'no-store'}
      );

      if (!response.ok) {
        select('record-status').textContent =
          response.status === 404
            ? 'Записи пока нет'
            : 'Статус недоступен';

        return;
      }

      const data = await response.json();

      select('record-status').textContent =
        labels[data.status] || 'Статус недоступен';

      if (data.status === 'failed' && data.error) {
        select('record-status').textContent +=
          ' · ' + data.error;
      }

      select('record-dot').classList.toggle(
        'on',
        data.status === 'recording'
      );

      const player = select('record-player');

      if (data.status === 'ready' && player.hidden) {
        player.src =
          '/api/classroom/recordings/' + data.id + '/play/';

        player.hidden = false;

      } else if (
        data.status !== 'ready' &&
        !player.hidden
      ) {
        player.hidden = true;
        player.removeAttribute('src');
        player.load();
      }

    } catch {
      select('record-status').textContent =
        'Не удалось получить статус записи';
    }
  }

  const checkRecording = async () => {
    await recording();

    setTimeout(checkRecording, 4000);
  };

  checkRecording();
})();