window.createDiagramPreview = function (filename) {
  'use strict';
  const find = name => document.getElementById('diagram-' + name);
  const source = document.getElementById('interview-diagram-source');
  const panel = document.getElementById('interview-diagram-panel');
  const canvas = find('canvas'), image = find('image'), message = find('message');
  const full = find('full');
  let frame, ready = false, running = false, pending, timer, timeout, version = 0;
  let url, zoom = 1, x = 0, y = 0, drag;

  function edit(on) {
    find('editor').hidden = !on;
    find('view').setAttribute('aria-pressed', String(!on));
    find('edit').setAttribute('aria-pressed', String(on));
  }
  find('view').onclick = () => edit(false);
  find('edit').onclick = () => { edit(true); source.focus(); };
  find('expand').onclick = () => {
    if (full.open) return full.close();
    full.append(panel);
    find('expand').textContent = uiText('Свернуть');
    full.showModal();
  };
  full.onclose = () => {
    document.getElementById('interview-diagram-slot').append(panel);
    find('expand').textContent = uiText('На весь экран');
    find('expand').focus();
  };

  function position() {
    const limitX = Math.max(0, (image.naturalWidth * zoom - canvas.clientWidth) / 2 + 14);
    const limitY = Math.max(0, (image.naturalHeight * zoom - canvas.clientHeight) / 2 + 14);
    x = Math.max(-limitX, Math.min(limitX, x));
    y = Math.max(-limitY, Math.min(limitY, y));
    const left = (canvas.clientWidth - image.naturalWidth * zoom) / 2 + x;
    const top = (canvas.clientHeight - image.naturalHeight * zoom) / 2 + y;
    image.style.transform = 'translate(' + left + 'px,' + top + 'px) scale(' + zoom + ')';
    find('scale').textContent = Math.max(1, Math.round(zoom * 100)) + '%';
  }
  function fit() {
    if (image.hidden || !canvas.clientWidth) return;
    zoom = Math.min(1.5, (canvas.clientWidth - 28) / image.naturalWidth, (canvas.clientHeight - 28) / image.naturalHeight);
    x = y = 0;
    position();
  }
  new ResizeObserver(fit).observe(canvas);
  find('fit').onclick = fit;
  function scale(factor) {
    const next = Math.min(6, Math.max(Math.min(zoom, .05), zoom * factor));
    x *= next / zoom;
    y *= next / zoom;
    zoom = next;
    position();
  }
  find('minus').onclick = () => scale(.8);
  find('plus').onclick = () => scale(1.25);
  image.onpointerdown = event => {
    image.setPointerCapture(event.pointerId);
    drag = {left: event.clientX - x, top: event.clientY - y};
  };
  image.onpointermove = event => {
    if (!drag) return;
    x = event.clientX - drag.left;
    y = event.clientY - drag.top;
    position();
  };
  image.onlostpointercapture = () => { drag = null; };

  function state(text, error = false) {
    message.hidden = !text;
    message.textContent = uiText(text);
    message.classList.toggle('error', error);
    image.hidden = Boolean(text);
    for (const id of ['minus','plus','fit','png','svg']) find(id).disabled = Boolean(text);
    find('scale').hidden = Boolean(text);
  }
  function invalid() {
    state('Не удалось построить схему. Проверьте синтаксис во вкладке «Код».', true);
  }
  function send() {
    if (!pending || running) return;
    if (!frame) {
      frame = document.createElement('iframe');
      frame.setAttribute('sandbox','allow-scripts');
      frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:1024px;height:768px;visibility:hidden';
      frame.tabIndex = -1;
      frame.title = 'Mermaid';
      frame.srcdoc = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src ${location.origin}; style-src 'unsafe-inline'">
        <script src="/vendor/mermaid-13.0.0.min.js"></script><script src="/diagram-renderer.js"></script>`;
      document.body.append(frame);
    }
    clearTimeout(timeout);
    timeout = setTimeout(() => {
      frame.remove();
      frame = null;
      ready = running = false;
      pending = null;
      if (!url && source.value.trim()) state('Не удалось загрузить схему. Измените код или обновите страницу.', true);
    }, 15000);
    if (!ready) return;
    running = true;
    frame.contentWindow.postMessage(pending, '*');
    pending = null;
  }
  window.addEventListener('message', event => {
    if (!frame || event.source !== frame.contentWindow) return;
    const data = event.data;
    clearTimeout(timeout);
    if (data.ready) ready = true;
    else {
      running = false;
      if (data.id === version) {
        if (data.error) invalid();
        else {
          url = URL.createObjectURL(new Blob([data.svg], {type:'image/svg+xml'}));
          image.onload = () => { if (data.id === version) { state(''); fit(); } };
          image.onerror = () => { if (data.id === version) invalid(); };
          image.src = url;
        }
      }
    }
    send();
  });
  function refresh(reset = true) {
    if (reset) edit(false);
    const text = source.value.trim();
    version++;
    clearTimeout(timer);
    pending = null;
    if (url) URL.revokeObjectURL(url);
    url = null;
    image.removeAttribute('src');
    find('export-error').hidden = true;
    if (!text) return state('Создайте схему с AI или вставьте Mermaid во вкладке «Код».');
    state('Строим схему…');
    timer = setTimeout(() => { pending = {id:version, source:text}; send(); }, reset ? 0 : 350);
  }
  source.addEventListener('input', () => refresh(false));
  function download(href, ext) {
    const link = document.createElement('a');
    link.href = href;
    link.download = filename() + '.' + ext;
    link.click();
  }
  find('svg').onclick = () => download(url, 'svg');
  find('png').onclick = () => {
    try {
      const png = document.createElement('canvas');
      const factor = Math.min(2, 4096 / Math.max(image.naturalWidth, image.naturalHeight));
      png.width = Math.max(1, Math.ceil(image.naturalWidth * factor));
      png.height = Math.max(1, Math.ceil(image.naturalHeight * factor));
      const context = png.getContext('2d');
      context.fillStyle = 'white';
      context.fillRect(0, 0, png.width, png.height);
      context.drawImage(image, 0, 0, png.width, png.height);
      download(png.toDataURL(), 'png');
    } catch {
      find('export-error').hidden = false;
      find('export-error').textContent = uiText('Не удалось скачать PNG. Попробуйте SVG.');
    }
  };
  return refresh;
};
