import {mountBoard, serializeAsJSON, exportToBlob, getSceneVersion} from '/board-sdk/sdk.js';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const scope = {task_id:params.get('doc'), task_tree_id:params.get('tree'), task_metric_tree_id:params.get('metric')};
const status = text => { $('board-status').textContent = text; };
let api, revision, baseline, previousVersion, previousFiles, previousBackground;
let dirty = false, saving = null, timer, conflict = false;
let transfer;
const viewKey = 'architect.board-view.' + scope.task_id;
function savedView() {
  try {
    const {scrollX, scrollY, zoom} = JSON.parse(localStorage.getItem(viewKey));
    if ([scrollX, scrollY, zoom].every(Number.isFinite) && zoom > 0) return {scrollX, scrollY, zoom:{value:zoom}};
  } catch {}
}
async function request(action, data = {}) {
  const res = await fetch('/api/task-boards/' + action, {
    method:'POST', headers:{'Content-Type':'application/json', 'X-Architect-Request':'1', 'X-Architect-Language':uiLanguage},
    body: JSON.stringify({...scope, ...data})
  });
  const result = await res.json();
  if (!res.ok) throw Object.assign(Error(result.error), {status:res.status});
  return result;
}
function sceneJSON() {
  return serializeAsJSON(api.getSceneElements(), api.getAppState(), api.getFiles(), 'local');
}
// Pictures the server already has. A save sends the scene without pictures plus the new ones, in parts.
let savedFiles = new Set();
const FILE_BATCH = 8 * 1024 * 1024;
function sceneData() {
  return serializeAsJSON(api.getSceneElements(), api.getAppState(), {}, 'local');
}
function unsavedFiles() {
  const used = new Set(api.getSceneElements().map(el => el.fileId).filter(Boolean));
  const batch = {};
  let size = 0;
  for (const [id, file] of Object.entries(api.getFiles())) {
    if (!used.has(id) || savedFiles.has(id)) continue;
    if (size && size + file.dataURL.length > FILE_BATCH) break;
    batch[id] = file;
    size += file.dataURL.length;
  }
  return batch;
}
function save() {
  clearTimeout(timer);
  if (saving) return saving;
  if (conflict || !dirty) return Promise.resolve(!conflict);
  saving = (async () => {
    try {
      while (dirty) {
        const scene = sceneData();
        const files = unsavedFiles();
        if (scene !== baseline || Object.keys(files).length) {
          status(uiText('Сохранение…'));
          const result = await request('save', {scene:{...JSON.parse(scene), files}, revision});
          revision = result.revision;
          baseline = scene;
          for (const id in files) savedFiles.add(id);
        }
        dirty = sceneData() !== baseline || Object.keys(unsavedFiles()).length > 0;
      }
      $('retry').hidden = true;
      status(uiText('Сохранено'));
      return true;
    } catch (error) {
      conflict = error.status === 409;
      $('retry').hidden = conflict;
      status(error.message);
      return false;
    }
  })().finally(() => { saving = null; });
  return saving;
}
function selection(elements, state) {
  const ids = new Set(Object.keys(state.selectedElementIds).filter(id => state.selectedElementIds[id]));
  for (const el of elements) if (ids.has(el.frameId)) ids.add(el.id);
  return elements.filter(el => !el.isDeleted && (ids.has(el.id) || ids.has(el.containerId)));
}
function questionTexts(elements) {
  return elements.filter(el => !el.isDeleted && el.type === 'text')
    .map(el => (el.originalText ?? el.text).trim()).filter(Boolean);
}
function onChange(elements, state, files) {
  if (!api) return;
  const chosen = selection(elements, state);
  $('fragment').disabled = chosen.length === 0;
  const selectedTexts = questionTexts(chosen);
  const count = chosen.length ? selectedTexts.length : questionTexts(elements).length;
  $('question').disabled = count === 0;
  const label = chosen.length ? uiText('Добавить вопросы ({0})', count) : uiText('Выбрать надписи');
  if ($('question').textContent !== label) $('question').textContent = label;
  $('selection-hint').textContent = chosen.length
    ? uiText('Выделено объектов: {0}', chosen.length)
    : uiText('Выделите надписи или выберите их из списка');
  const version = getSceneVersion(elements);
  if (version === previousVersion && files === previousFiles && previousBackground === state.viewBackgroundColor) return;
  previousVersion = version;
  previousFiles = files;
  previousBackground = state.viewBackgroundColor;
  if (baseline === undefined) { baseline = sceneData(); return; }
  if (conflict) return;
  dirty = true;
  clearTimeout(timer);
  timer = setTimeout(save, 400);
}
function taskUrl(path) {
  const target = new URL(path, location.origin);
  target.search = params.toString();
  if (scope.task_tree_id) target.searchParams.set('tree', scope.task_tree_id);
  return target;
}
function notify(text, url, linkLabel) {
  $('feedback').textContent = text;
  $('feedback').hidden = false;
  const link = document.createElement('a');
  link.href = url;
  link.textContent = uiText(linkLabel);
  link.onclick = leaveBoard;
  $('feedback').append(' ', link);
}
$('retry').onclick = save;
// On a phone the stage links move into the ⋯ menu so the header leaves room for the canvas.
const phone = matchMedia('(max-width: 700px)');
function placeStages() {
  const stages = document.querySelector('.board-stages');
  if (phone.matches) $('menu-items').prepend(stages);
  else $('board-menu').before(stages);
}
phone.addEventListener('change', placeStages);
placeStages();
window.addEventListener('beforeunload', event => { if (dirty || saving) event.preventDefault(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) save(); });
// Position and zoom stay in this browser, so moving around the board never changes its saved version.
window.addEventListener('pagehide', () => {
  if (!api) return;
  const {scrollX, scrollY, zoom} = api.getAppState();
  try { localStorage.setItem(viewKey, JSON.stringify({scrollX, scrollY, zoom:zoom.value})); } catch {}
});
async function leaveBoard(event) {
  if (event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  const target = event.currentTarget.href;
  if (await save()) location.assign(target);
}
$('tasks').onclick = $('problems').onclick = $('document-link').onclick = leaveBoard;
$('download').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([sceneJSON()], {type:'application/json'}));
  link.download = $('board-title').textContent + '.excalidraw';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  $('board-menu').open = false;
};
for (const mode of ['question', 'fragment']) {
  $(mode).onclick = async () => {
    const scene = api.getSceneElements();
    const elements = selection(scene, api.getAppState());
    const isText = mode === 'fragment' && elements.length > 0 && elements.every(el => el.type === 'text');
    const current = {mode:isText ? 'text' : mode, elements, id:crypto.randomUUID()};
    transfer = current;
    const question = mode === 'question';
    const documentTitle = isText ? 'Добавить текст в документ' : 'Добавить фрагмент в документ';
    $('transfer-title').textContent = uiText(question ? 'Добавить в дерево проблем' : documentTitle);
    $('section-label').hidden = question;
    const texts = question ? questionTexts(elements.length ? elements : scene) : [];
    const single = texts.length === 1;
    $('question-label').hidden = $('answer-label').hidden = !single;
    $('question-text').value = single ? texts[0] : '';
    $('question-text').required = single;
    $('batch').hidden = texts.length < 2;
    $('batch-list').replaceChildren();
    if (!$('batch').hidden) {
      for (const text of texts) {
        const label = document.createElement('label');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = true;
        checkbox.value = text;
        label.append(checkbox, text);
        $('batch-list').append(label);
      }
    }
    $('document-text-label').hidden = !isText;
    $('document-text').disabled = true;
    $('document-text').required = isText;
    $('document-text').value = '';
    $('apply').disabled = isText;
    $('answer').value = $('transfer-error').textContent = '';
    $('transfer').showModal();
    if (isText) {
      try {
        const ordered = [...elements].sort((a, b) => a.y - b.y || a.x - b.x);
        const {text} = await request('text-preview', {labels:questionTexts(ordered)});
        if (transfer !== current || !$('transfer').open) return;
        $('document-text').value = text;
        $('document-text').disabled = $('apply').disabled = false;
      } catch (error) {
        if (transfer === current) $('transfer-error').textContent = error.message;
      }
    }
  };
}
$('cancel').onclick = () => $('transfer').close();
$('batch').onchange = () => { $('apply').disabled = !$('batch').querySelector(':checked'); };
$('transfer').oncancel = event => { if ($('cancel').disabled) event.preventDefault(); };
$('transfer').querySelector('form').onsubmit = async event => {
  event.preventDefault();
  if ($('apply').disabled) return;
  $('apply').disabled = $('cancel').disabled = true;
  try {
    if (!await save()) throw Error($('board-status').textContent);
    if (transfer.mode === 'question') {
      const item = {question:$('question-text').value.trim(), answer:$('answer').value.trim()};
      const batch = !$('batch').hidden;
      const questions = Array.from($('batch-list').querySelectorAll(':checked'), box => ({question:box.value}));
      const result = await request('question', batch ? {questions} : item);
      scope.task_tree_id = result.tree_id;
      const target = taskUrl('/problem-space.html');
      $('problems').href = target;
      $('document-link').href = taskUrl('/design-docs.html');
      if (batch) {
        let message = uiText('Добавлено вопросов: {0}.', result.added);
        const skipped = questions.length - result.added;
        if (skipped) message += ' ' + uiText('Уже в дереве: {0}.', skipped);
        notify(message, target, 'Открыть дерево');
      } else {
        target.hash = 'board-question';
        try {
          sessionStorage.setItem('architect.board-question.' + scope.task_id, JSON.stringify({...item, tree:result.tree_id}));
        } catch {}
        notify(uiText(result.added === 0 ? 'Вопрос уже есть в дереве.' : 'Вопрос добавлен в дерево проблем.'), target, 'Открыть вопрос');
      }
    } else if (transfer.mode === 'text') {
      const section = $('section').value;
      await request('add-text', {id:transfer.id, section, text:$('document-text').value});
      const target = taskUrl('/design-docs.html');
      target.hash = 'doc-section-' + section;
      notify(uiText('Текст добавлен в раздел документа.'), target, 'Показать в документе');
    } else {
      const image = await exportToBlob({elements:transfer.elements, files:api.getFiles(), mimeType:'image/png',
        appState:{...api.getAppState(), exportBackground:true, exportEmbedScene:false, exportWithDarkMode:false}});
      const dataURL = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(image);
      });
      await request('add-figure', {id:transfer.id, section:$('section').value, image:dataURL});
      const target = taskUrl('/design-docs.html');
      target.hash = 'board-figure-' + transfer.id;
      notify(uiText('Фрагмент добавлен в раздел документа.'), target, 'Показать в документе');
    }
    $('transfer').close();
  } catch (error) {
    $('transfer-error').textContent = error.message;
  } finally { $('apply').disabled = $('cancel').disabled = false; }
};
async function start() {
  if (params.has('project')) $('tasks').href = '/?project=' + encodeURIComponent(params.get('project'));
  const {title, scene, revision:version} = await request('get');
  revision = version;
  savedFiles = new Set(Object.keys(scene?.files || {}));
  $('problems').href = taskUrl('/problem-space.html');
  $('document-link').href = taskUrl('/design-docs.html');
  $('problems').hidden = $('document-link').hidden = false;
  $('question').textContent = uiText('Выбрать надписи');
  $('selection-hint').textContent = uiText('Выделите надписи или выберите их из списка');
  $('board-title').textContent = title;
  document.title = title + ' · ' + uiText('Доска');
  const sections = [['problem','Проблема и текущий процесс'], ['target','Цели, таргет и антицели'],
    ['metric_validation','Метрики'], ['dataset','Датасет'], ['validation','Валидация'], ['model_training','Решение, альтернативы и обучение']];
  for (const [key, label] of sections) $('section').add(new Option(uiText(label), key));
  const view = savedView();
  mountBoard($('canvas'), {langCode:uiLanguage === 'en' ? 'en' : 'ru-RU', name:title,
    initialData:scene ? {...scene, appState:{...scene.appState, ...view}, scrollToContent:!view} : undefined,
    validateEmbeddable:() => false,
    excalidrawAPI:instance => { api = instance; $('download').disabled = false; }, onChange});
}
start().catch(error => status(error.message));
