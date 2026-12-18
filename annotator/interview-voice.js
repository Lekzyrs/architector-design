'use strict';

window.interviewDictation = ({button, retry, timer, note, status, install, transcribe, addText, changed}) => {
  const OfflineAudio = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  const supported = Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && OfflineAudio);
  let capability = null;
  let attempt = null;
  let retryAudio = null;
  let blocked = false;
  let installing = false;
  const dialog = document.getElementById('voice-setup');
  const error = document.getElementById('voice-setup-error');
  const confirm = document.getElementById('voice-install');

  function render() {
    const recording = attempt?.phase === 'recording';
    button.disabled = !supported || !capability || installing || blocked || Boolean(attempt && !recording);
    button.setAttribute('aria-pressed', String(recording));
    button.textContent = uiText(recording ? 'Остановить и расшифровать' : 'Микрофон');
    retry.hidden = !retryAudio;
    retry.disabled = blocked || Boolean(attempt);
    timer.hidden = !recording;
  }

  function update(message = '') {
    status.textContent = message ? uiText(message) : '';
    render();
    changed();
  }

  function release(value) {
    clearTimeout(value?.limit);
    clearInterval(value?.clock);
    for (const track of value?.stream?.getTracks() || []) track.stop();
  }

  function finish(message = '') {
    const ended = attempt;
    attempt = null;
    release(ended);
    update(message);
  }

  function showTime(start) {
    const elapsed = Math.floor((performance.now() - start) / 1000);
    timer.textContent = Math.floor(elapsed / 60) + ':' + String(elapsed % 60).padStart(2, '0');
  }

  async function encodeAudio(recording) {
    const rate = capability.sample_rate;
    const decoder = new OfflineAudio(1, 1, rate);
    const decoded = await decoder.decodeAudioData(await recording.arrayBuffer());
    const frames = Math.min(Math.round(decoded.duration * rate), capability.max_seconds * rate);
    if (!frames) throw new Error();
    const mono = new OfflineAudio(1, frames, rate);
    const source = mono.createBufferSource();
    source.buffer = decoded;
    source.connect(mono.destination);
    source.start();
    const samples = (await mono.startRendering()).getChannelData(0);
    const pcm = new DataView(new ArrayBuffer(samples.length * 2));
    for (let index = 0; index < samples.length; index++) {
      const sample = Math.max(-1, Math.min(1, samples[index]));
      pcm.setInt16(index * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
    }
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(',', 2)[1]);
      reader.onerror = reject;
      reader.readAsDataURL(new Blob([pcm.buffer]));
    });
  }

  async function send(value, audio) {
    value.phase = 'transcribing';
    value.controller = new AbortController();
    retryAudio = audio;
    update('Расшифровываем запись на этом компьютере…');
    try {
      const response = await transcribe(audio, value.controller.signal);
      if (attempt !== value) return;
      retryAudio = null;
      const fits = addText(response.text);
      finish(fits ? 'Расшифровка добавлена в черновик.' : 'В черновик поместилась только часть расшифровки.');
    } catch (error) {
      if (attempt !== value) return;
      if (error.status === 400 || error.status === 422) retryAudio = null;
      finish(error.message);
    }
  }

  async function transcribeRecording(value) {
    if (attempt !== value) return;
    release(value);
    value.phase = 'encoding';
    update('Готовим запись…');
    const recording = new Blob(value.chunks, {type: value.recorder.mimeType});
    value.chunks = [];
    if (!recording.size) {
      finish('Речь не распознана. Попробуйте ещё раз.');
      return;
    }
    let audio;
    try {
      audio = await encodeAudio(recording);
    } catch {
      if (attempt === value) finish('Не удалось подготовить запись. Попробуйте ещё раз.');
      return;
    }
    if (attempt === value) await send(value, audio);
  }

  function stop(value) {
    if (attempt !== value || value.phase !== 'recording') return;
    value.phase = 'encoding';
    update('Готовим запись…');
    if (value.recorder.state !== 'inactive') value.recorder.stop();
  }

  async function start() {
    const value = {phase: 'opening', chunks: []};
    attempt = value;
    update('Запускаем микрофон…');
    try {
      value.stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1}});
      if (attempt !== value) {
        release(value);
        return;
      }
      value.recorder = new MediaRecorder(value.stream, {audioBitsPerSecond: 64_000});
      value.recorder.ondataavailable = event => {
        if (attempt === value && event.data.size) value.chunks.push(event.data);
      };
      value.recorder.onstop = () => transcribeRecording(value);
      value.recorder.onerror = () => {
        if (attempt === value) finish('Не удалось подготовить запись. Попробуйте ещё раз.');
      };
      value.recorder.start(500);
      retryAudio = null;
      value.phase = 'recording';
      const started = performance.now();
      showTime(started);
      value.clock = setInterval(() => showTime(started), 1000);
      value.limit = setTimeout(() => stop(value), capability.max_seconds * 1000);
      update('Записываем ответ…');
    } catch (error) {
      if (attempt !== value) return;
      finish(error.name === 'NotAllowedError'
        ? 'Разрешите доступ к микрофону в браузере.'
        : 'Не удалось открыть микрофон.');
    }
  }

  function configure(config) {
    capability = config;
    note.textContent = uiText(!supported ? 'Запись с микрофона недоступна в этом браузере.'
      : installing ? 'Устанавливаем распознавание речи… Можно продолжать печатать.'
      : !config?.available ? 'Нажмите «Микрофон», чтобы установить распознавание речи.'
      : 'После остановки запись расшифруется на этом компьютере. Проверьте черновик перед отправкой.');
    render();
  }

  document.getElementById('voice-cancel').onclick = () => dialog.close();
  confirm.onclick = async () => {
    if (installing) return;
    installing = true;
    dialog.close();
    error.hidden = true;
    status.textContent = '';
    configure(capability);
    try {
      const result = await install();
      if (!result.available) throw new Error();
      capability = result;
      status.textContent = uiText('Готово. Нажмите «Микрофон», чтобы начать запись.');
    } catch (failure) {
      error.textContent = failure.status ? failure.message : uiText('Проверьте подключение и повторите установку.');
      error.hidden = false;
      status.textContent = error.textContent;
    } finally {
      installing = false;
      configure(capability);
    }
  };

  button.onclick = () => {
    if (attempt?.phase === 'recording') stop(attempt);
    else if (!button.disabled && !capability.available) dialog.showModal();
    else if (!button.disabled) start();
  };
  retry.onclick = () => {
    if (!attempt && !blocked && retryAudio) {
      attempt = {};
      send(attempt, retryAudio);
    }
  };

  function reset() {
    const previous = attempt;
    attempt = null;
    retryAudio = null;
    previous?.controller?.abort();
    if (previous?.recorder && previous.recorder.state !== 'inactive') previous.recorder.stop();
    release(previous);
    update();
  }

  window.addEventListener('pagehide', reset);
  render();
  return {
    active: () => Boolean(attempt),
    configure,
    setDisabled(disabled) {
      blocked = disabled;
      render();
    },
    reset
  };
};
