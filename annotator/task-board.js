import {mountBoard, serializeAsJSON, exportToBlob, getSceneVersion} from '/board-sdk/sdk.js';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const scope = {task_id:params.get('doc'), task_tree_id:params.get('tree'), task_metric_tree_id:params.get('metric')};
const status = text => { $('board-status').textContent = text; };
let api, revision, baseline, previousVersion, previousFiles, previousBackground;
let dirty = false, saving = null, timer, conflict = false;
let transfer, feedbackTimer;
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
function save() {
  clearTimeout(timer);
  if (saving) return saving;
  if (conflict || !dirty) return Promise.resolve(!conflict);
  saving = (async () => {
    try {
      while (dirty) {
        const scene = sceneJSON();
        if (scene !== baseline) {
          status(uiText('Сохранение…'));
          const result = await request('save', {scene:JSON.parse(scene), revision});
          revision = result.revision;
          baseline = scene;
        }
        dirty = sceneJSON() !== baseline;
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
function onChange(elements, state, files) {
  if (!api) return;
  const chosen = selection(elements, state);
  $('fragment').disabled = chosen.length === 0;
  $('question').disabled = chosen.filter(el => el.type === 'text' && el.text.trim()).length !== 1;
  const version = getSceneVersion(elements);
  if (version === previousVersion && files === previousFiles && previousBackground === state.viewBackgroundColor) return;
  previousVersion = version;
  previousFiles = files;
  previousBackground = state.viewBackgroundColor;
  if (baseline === undefined) { baseline = sceneJSON(); return; }
  if (conflict) return;
  dirty = true;
  clearTimeout(timer);
  timer = setTimeout(save, 400);
}
function treeUrl() {
  const target = new URL('/problem-space.html', location.origin);
  target.search = params.toString();
  if (scope.task_tree_id) target.searchParams.set('tree', scope.task_tree_id);
  return target;
}
function notify(text, questionUrl) {
  clearTimeout(feedbackTimer);
  $('feedback').textContent = text;
  $('feedback').hidden = false;
  if (questionUrl) {
    const link = document.createElement('a');
    link.href = questionUrl;
    link.textContent = uiText('Открыть вопрос');
    link.onclick = leaveBoard;
    $('feedback').append(' ', link);
  } else {
    feedbackTimer = setTimeout(() => { $('feedback').hidden = true; }, 4500);
  }
}
$('retry').onclick = save;
window.addEventListener('beforeunload', event => { if (dirty || saving) event.preventDefault(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) save(); });
async function leaveBoard(event) {
  if (event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  const target = event.currentTarget.href;
  if (await save()) location.assign(target);
}
$('tasks').onclick = $('problems').onclick = leaveBoard;
$('download').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([sceneJSON()], {type:'application/json'}));
  link.download = $('board-title').textContent + '.excalidraw';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
for (const mode of ['question', 'fragment']) {
  $(mode).onclick = () => {
    const elements = selection(api.getSceneElements(), api.getAppState());
    transfer = {mode, elements, id:crypto.randomUUID()};
    const question = mode === 'question';
    $('transfer-title').textContent = uiText(question ? 'Добавить в дерево проблем' : 'Добавить фрагмент в документ');
    $('section-label').hidden = question;
    $('question-label').hidden = $('answer-label').hidden = !question;
    $('question-text').value = question ? elements.find(el => el.type === 'text' && el.text.trim()).text : '';
    $('question-text').required = question;
    $('answer').value = $('transfer-error').textContent = '';
    $('transfer').showModal();
  };
}
$('cancel').onclick = () => $('transfer').close();
$('transfer').oncancel = event => { if ($('apply').disabled) event.preventDefault(); };
$('transfer').querySelector('form').onsubmit = async event => {
  event.preventDefault();
  if ($('apply').disabled) return;
  $('apply').disabled = $('cancel').disabled = true;
  try {
    if (!await save()) throw Error($('board-status').textContent);
    if (transfer.mode === 'question') {
      const item = {question:$('question-text').value.trim(), answer:$('answer').value.trim()};
      const result = await request('question', item);
      scope.task_tree_id = result.tree_id;
      const target = treeUrl();
      target.hash = 'board-question';
      try {
        sessionStorage.setItem('architect.board-question.' + scope.task_id, JSON.stringify({...item, tree:result.tree_id}));
      } catch {}
      $('problems').href = target;
      notify(uiText('Вопрос добавлен в дерево проблем.'), target);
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
      notify(uiText('Фрагмент добавлен в раздел документа.'));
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
  $('problems').href = treeUrl();
  $('problems').hidden = false;
  $('board-title').textContent = title;
  document.title = title + ' · ' + uiText('Доска');
  const sections = [['problem','Проблема и текущий процесс'], ['target','Цели, таргет и антицели'],
    ['metric_validation','Метрики'], ['dataset','Датасет'], ['validation','Валидация'], ['model_training','Решение, альтернативы и обучение']];
  for (const [key, label] of sections) $('section').add(new Option(uiText(label), key));
  mountBoard($('canvas'), {langCode:uiLanguage === 'en' ? 'en' : 'ru-RU', name:title,
    initialData:scene ? {...scene, scrollToContent:true} : undefined, validateEmbeddable:() => false,
    excalidrawAPI:instance => { api = instance; $('download').disabled = false; }, onChange});
}
start().catch(error => status(error.message));
