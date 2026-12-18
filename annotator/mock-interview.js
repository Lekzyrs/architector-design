(() => {
  'use strict';

  const $ = id => document.getElementById('interview-' + id);
  const lastKey = 'architect.interview-session.last';
  const legacyKey = 'architect.mock-interview.v1';
  const categories = new Map([
    ['all', 'Все вопросы'], ['ml', 'Кейсы ML'], ['note', 'Отдельные вопросы'],
    ['photo', 'Вопросы из фото'], ['built-in', 'Встроенные вопросы']
  ]);
  const ratings = ['Не раскрыто', 'Частично', 'Обосновано'];
  let guide, bank, selected, session, startAttempt;
  let lastSession = '';
  let busy = false;
  let diagramSession = '';
  let diagramBusy = false;
  let reportCriteria = [];
  let noteTarget;
  let folderLocation;
  let folderBusy = false;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  async function api(action, body = {}, signal) {
    const resource = action === 'guide' ? 'mock-interview' : 'interview-sessions';
    const response = await fetch('/api/' + resource + '/' + action, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Architect-Request': '1',
        'X-Architect-Language': uiLanguage
      },
      body: JSON.stringify(body), signal
    });
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(result.error || uiText('Не удалось выполнить запрос.'));
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function draftKey(value, index) {
    const section = index === 'discussion' ? index : guide.stages[index].id;
    return 'architect.interview-session.draft.' + value.id + '.' + section;
  }

  function getDraft(index = session.stage) {
    try {
      const draft = sessionStorage.getItem(draftKey(session, index));
      if (draft !== null) return draft;
      if (index !== 'discussion' && session.question.kind === 'built-in' && !session.rounds[index].length) {
        const legacy = JSON.parse(sessionStorage.getItem(legacyKey));
        const id = session.question.id.replace(/^built-in-/, '');
        const oldResponse = legacy?.attempts?.[id]?.[guide.stages[index].id]?.response;
        if (typeof oldResponse === 'string') return oldResponse;
      }
    } catch {
      $('storage-error').hidden = false;
    }
    return '';
  }

  function saveDraft(value, index, text) {
    try {
      sessionStorage.setItem(draftKey(value, index), text);
      $('storage-error').hidden = true;
    } catch {
      $('storage-error').hidden = false;
    }
  }

  function diagramName() {
    const title = session.question.title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').slice(0, 70).replace(/^-|-$/g, '');
    return (title || 'interview') + '-diagram';
  }
  const refreshDiagram = window.createDiagramPreview(diagramName);

  function diagramKey(id) {
    return 'architect.interview-session.diagram.' + id;
  }

  function loadDiagram() {
    if (diagramSession === session.id) return;
    diagramSession = session.id;
    let saved;
    $('diagram-storage-error').hidden = true;
    try {
      saved = JSON.parse(localStorage.getItem(diagramKey(diagramSession)));
    } catch {
      $('diagram-storage-error').hidden = false;
    }
    $('diagram-prompt').value = typeof saved?.prompt === 'string' ? saved.prompt : '';
    $('diagram-source').value = typeof saved?.mermaid === 'string' ? saved.mermaid : '';
    refreshDiagram();
    $('diagram').open = Boolean($('diagram-prompt').value || $('diagram-source').value);
    $('diagram-status').textContent = '';
    $('diagram-error').hidden = true;
  }

  function saveDiagram() {
    try {
      const key = diagramKey(diagramSession);
      const prompt = $('diagram-prompt').value;
      const mermaid = $('diagram-source').value;
      if (prompt || mermaid) localStorage.setItem(key, JSON.stringify({prompt, mermaid}));
      else localStorage.removeItem(key);
      $('diagram-storage-error').hidden = true;
    } catch {
      $('diagram-storage-error').hidden = false;
    }
  }

  async function generateDiagram(event) {
    event.preventDefault();
    if (!session || busy || diagramBusy) return;
    const draft = !session.report && !stateFor(session.stage).done ? $('response').value : '';
    const payload = {id: session.id, prompt: $('diagram-prompt').value, mermaid: $('diagram-source').value, draft};
    diagramBusy = true;
    $('diagram-error').hidden = true;
    $('diagram-status').textContent = uiText('AI готовит диаграмму…');
    updateControls();
    try {
      const {mermaid} = await api('diagram', payload);
      $('diagram-source').value = mermaid;
      saveDiagram();
      refreshDiagram();
      $('diagram-status').textContent = '';
    } catch (error) {
      $('diagram-status').textContent = '';
      $('diagram-error').textContent = error.message;
      $('diagram-error').hidden = false;
    } finally {
      diagramBusy = false;
      updateControls();
    }
  }

  function downloadDiagram() {
    const source = $('diagram-source').value.trim();
    if (!source) return;
    const fenceLength = (source.match(/`+/g) || []).reduce((length, run) => Math.max(length, run.length + 1), 3);
    const fence = '`'.repeat(fenceLength);
    const markdown = fence + 'mermaid\n' + source + '\n' + fence + '\n';
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([markdown], {type: 'text/markdown;charset=utf-8'}));
    link.download = diagramName() + '.md';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function setLocation(id = '') {
    const url = new URL(location.href);
    if (id) url.searchParams.set('session', id);
    else url.searchParams.delete('session');
    history.replaceState(history.state, '', url);
  }

  function errorMessage(error = '', inBank = !$('library').hidden) {
    const target = $(inBank ? 'error' : 'action-error');
    target.textContent = typeof error === 'string' ? error : error.message;
    target.hidden = !error;
  }

  function waiting(message = '') {
    busy = Boolean(message);
    $('status').textContent = message ? uiText(message) : '';
    $('status').hidden = !message;
    updateControls();
  }

  function stateFor(index) {
    const answerCount = session.rounds[index].filter(turn => turn.kind === 'answer').length;
    return {
      answerCount,
      done: answerCount > session.followups,
      canClarify: index === 0
    };
  }

  const voice = window.interviewDictation({
    button: $('microphone'), retry: $('voice-retry'), timer: $('voice-time'),
    note: $('voice-note'), status: $('voice-status'),
    install: () => api('install-voice', {confirm: true}),
    transcribe: (audio, signal) => api('transcribe', {audio}, signal),
    addText(text) {
      const editor = $(session.report ? 'discussion-question' : 'response');
      const prefix = editor.value && !/\s$/.test(editor.value) ? editor.value + ' ' : editor.value;
      editor.value = (prefix + text).slice(0, editor.maxLength);
      editor.dispatchEvent(new Event('input'));
      return prefix.length + text.length <= editor.maxLength;
    },
    changed: updateControls
  });

  function updateControls() {
    $('search').disabled = $('category').disabled = $('followups').disabled = $('folder-open').disabled = busy;
    $('start').disabled = busy || !selected;
    $('resume').disabled = $('back').disabled = busy || diagramBusy;
    for (const id of ['questions', 'history-list']) {
      for (const button of $(id).querySelectorAll('button')) button.disabled = busy;
    }

    const visible = session && !$('workspace').hidden;
    const discussing = visible && Boolean(session.report);
    const state = visible && !discussing ? stateFor(session.stage) : null;
    const answering = Boolean(state && !state.done);
    const clarifying = Boolean(state?.canClarify);
    const editing = !busy && !voice.active();
    const canSend = editing && !diagramBusy && Boolean($('response').value.trim());
    $('response').readOnly = $('discussion-question').readOnly = !editing;
    voice.setDisabled(busy || (!answering && !clarifying && !discussing));
    $('answer').disabled = !answering || !canSend;
    $('clarify').disabled = !clarifying || !canSend;
    $('discussion-send').disabled = !discussing || !editing || diagramBusy || !$('discussion-question').value.trim();
    $('next').disabled = $('evaluate').disabled = !editing || diagramBusy;

    const hasDiagram = Boolean($('diagram-source').value.trim());
    $('diagram-generate').disabled = !visible || busy || diagramBusy;
    $('diagram-generate').textContent = uiText(hasDiagram ? 'Обновить с AI' : 'Создать с AI');
    $('diagram-download').disabled = !hasDiagram;
    $('diagram-prompt').readOnly = $('diagram-source').readOnly = diagramBusy;

    const highlightDisabled = busy || diagramBusy || voice.active();
    for (const {highlightButton, noteButton} of reportCriteria) {
      highlightButton.setAttribute('aria-disabled', String(highlightDisabled));
      noteButton.setAttribute('aria-disabled', String(highlightDisabled));
    }
    if ($('note-dialog').open) {
      $('note-text').readOnly = busy;
      $('note-cancel').disabled = busy;
      $('note-save').disabled = highlightDisabled || $('note-text').value.trim() === (highlightFor(noteTarget)?.note ?? '');
    }
  }

  function choose(question) {
    selected = question;
    $('preview').hidden = !question;
    for (const button of $('questions').querySelectorAll('button')) {
      button.setAttribute('aria-pressed', String(button.dataset.question === question?.id));
    }
    if (!question) return;
    $('preview-title').textContent = question.title;
    $('preview-prompt').textContent = question.prompt;
    $('preview-prompt').hidden = !question.prompt;
    $('preview-materials').textContent = question.photos > bank.max_photos
      ? uiText('Заметки {0} · Фото {1} (до {2} для AI)', question.notes, question.photos, bank.max_photos)
      : uiText('Заметки {0} · Фото {1}', question.notes, question.photos);
    $('preview-materials').hidden = !question.notes && !question.photos;
  }

  function renderBank() {
    const category = $('category').value;
    const terms = $('search').value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const questions = bank.questions.filter(question => {
      const searchable = [question.title, ...question.tags, question.prompt].join(' ').toLowerCase();
      return (category === 'all' || category === question.kind) && terms.every(term => searchable.includes(term));
    });
    $('questions').replaceChildren(...questions.map(question => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.question = question.id;
      button.append(element('strong', question.title));
      if (question.tags.length) button.append(element('span', question.tags.slice(0, 4).join(' · '), 'muted'));
      button.onclick = () => {
        choose(question);
        updateControls();
      };
      item.append(button);
      return item;
    }));
    choose(questions.find(question => question.id === selected?.id) || questions[0]);
    $('count').textContent = uiText('Вопросов: {0}', questions.length);
    $('resume').hidden = !lastSession;
    updateControls();
  }

  function setBank(value) {
    bank = value;
    voice.configure(bank.voice);
    const options = [...categories].filter(([kind]) => kind === 'all' || bank.questions.some(question => question.kind === kind));
    $('category').replaceChildren(...options.map(([kind, label]) => new Option(uiText(label), kind)));
    $('materials-path').textContent = uiText(bank.folder_available === false ? 'Папка недоступна · {0}' : 'Материалы · {0}', bank.path);
    $('folder-reset').hidden = !bank.custom_folder;
  }

  function updateFolderControls() {
    const path = $('folder-path').value;
    $('folder-path').readOnly = folderBusy;
    $('folder-go').disabled = folderBusy || !path;
    $('folder-parent').disabled = folderBusy || !folderLocation?.parent;
    $('folder-use').disabled = folderBusy || path !== folderLocation?.path;
    $('folder-reset').disabled = $('folder-cancel').disabled = folderBusy;
    for (const button of $('folder-list').querySelectorAll('button')) button.disabled = folderBusy;
  }

  function renderFolders(location) {
    folderLocation = location;
    $('folder-path').value = location.path;
    $('folder-list').replaceChildren(...location.folders.map(({name, path}) => {
      const item = document.createElement('li');
      const button = element('button', name);
      button.type = 'button';
      button.onclick = () => folderRequest('browse-folders', {path});
      item.append(button);
      return item;
    }));
  }

  async function folderRequest(action, body) {
    if (folderBusy) return;
    const browsing = action === 'browse-folders';
    const status = $('folder-status');
    folderBusy = true;
    $('folder-error').hidden = true;
    status.textContent = uiText(browsing ? 'Загружаем папки…' : 'Обновляем банк вопросов…');
    updateFolderControls();
    try {
      const result = await api(action, body);
      if (browsing) {
        renderFolders(result);
      } else {
        selected = startAttempt = null;
        $('search').value = '';
        errorMessage();
        setBank(result);
        renderBank();
        $('folder-dialog').close();
      }
    } catch (error) {
      $('folder-error').textContent = error.message;
      $('folder-error').hidden = false;
    } finally {
      folderBusy = false;
      status.textContent = folderLocation?.folders.length === 0 ? uiText('Вложенных папок нет.') : '';
      updateFolderControls();
      if ($('folder-dialog').open) $('folder-path').focus();
    }
  }

  function openFolderPicker() {
    folderLocation = null;
    $('folder-path').value = bank.path;
    $('folder-list').replaceChildren();
    $('folder-dialog').showModal();
    folderRequest('browse-folders', {});
  }

  function bankView(focus = true) {
    $('workspace').hidden = true;
    $('library').hidden = false;
    voice.reset();
    setLocation();
    errorMessage();
    renderBank();
    if ($('history').open) loadHistory();
    if (focus) $('bank-title').focus();
  }

  async function loadHistory() {
    const status = $('history-status');
    status.textContent = uiText('Загружаем историю…');
    status.hidden = false;
    try {
      const {sessions} = await api('history');
      const date = new Intl.DateTimeFormat(uiLanguage, {dateStyle: 'medium', timeStyle: 'short'});
      $('history-list').replaceChildren(...sessions.map(saved => {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        const state = saved.score === null
          ? uiText('В процессе') + ' · ' + guide.stages[saved.stage].title
          : uiText('Баллы для практики') + ' ' + saved.score + ' / ' + saved.max_score;
        button.append(element('strong', saved.title),
          element('span', state + ' · ' + date.format(new Date(saved.updated_at * 1000)), 'muted'));
        button.onclick = () => resume(saved.id);
        item.append(button);
        return item;
      }));
      if (sessions.length) status.hidden = true;
      else status.textContent = uiText('Сохранённых интервью пока нет.');
      updateControls();
    } catch (error) {
      status.textContent = error.message;
    }
  }

  function turnList(turns) {
    return turns.map(turn => {
      const candidate = ['clarification', 'answer', 'question'].includes(turn.kind);
      const item = document.createElement('li');
      item.className = 'interview-turn';
      item.dataset.role = candidate ? 'candidate' : 'interviewer';
      item.tabIndex = -1;
      item.append(element('span', candidate ? uiText('Вы') : 'AI', 'interview-turn-speaker'), element('p', turn.text));
      return item;
    });
  }

  function highlightFor({stage, criterion}) {
    return session.highlights?.[stage.id]?.[criterion];
  }

  function renderHighlights() {
    const saved = [];
    for (const row of reportCriteria) {
      const entry = highlightFor(row);
      row.item.toggleAttribute('data-highlighted', Boolean(entry));
      row.highlightButton.textContent = uiText(!entry ? 'Выделить' :
        entry.note ? 'Удалить отметку и заметку' : 'Снять отметку');
      row.noteButton.textContent = uiText(entry?.note ? 'Изменить заметку' : 'Добавить заметку');
      row.note.textContent = entry?.note ?? '';
      row.note.hidden = !entry?.note;
      if (!entry) continue;

      const item = document.createElement('li');
      const jump = element('button', row.title.textContent, 'interview-highlight-link');
      jump.type = 'button';
      jump.onclick = () => {
        row.item.closest('details').open = true;
        row.item.focus({preventScroll: true});
        row.item.scrollIntoView({block: 'nearest'});
      };
      item.append(element('span', row.stage.title, 'interview-rating-label'), jump,
        element('p', row.feedback, 'interview-feedback-text'));
      if (entry.note) item.append(element('p', entry.note, 'interview-saved-note'));
      saved.push(item);
    }
    $('highlights-title').textContent = `${uiText('Отметки и заметки')} (${saved.length})`;
    $('highlights-empty').hidden = Boolean(saved.length);
    $('highlights-list').replaceChildren(...saved);
  }

  async function saveHighlight(row, highlighted, note, errorTarget) {
    if (busy || diagramBusy || voice.active()) return false;
    const {id, revision} = session;
    errorTarget.hidden = true;
    $('highlight-status').textContent = '';
    waiting('Сохраняем отметку…');
    try {
      const result = await api('highlight', {id, revision, stage: row.stage.id, criterion: row.criterion, highlighted, note});
      session = result.session;
      renderHighlights();
      return true;
    } catch (error) {
      let message = error.message;
      if (error.status === 409) {
        try {
          const latest = (await api('get', {id})).session;
          if (latest.revision > revision) {
            session = latest;
            renderHighlights();
            renderDiscussion();
            const entry = highlightFor(row);
            if (highlighted ? entry?.note === note : !entry) return true;
            message = uiText('Интервью обновилось. Проверьте текущие отметки и попробуйте снова.');
          }
        } catch {}
      }
      errorTarget.textContent = message;
      errorTarget.hidden = false;
      return false;
    } finally {
      waiting();
    }
  }

  function ratingItem(stage, criterion, label, rating) {
    const item = document.createElement('li');
    item.tabIndex = -1;
    const title = element('strong', label);
    title.id = `interview-rating-${stage.id}-${criterion}`;

    const heading = element('div', '', 'interview-rating-heading');
    const actions = element('div', '', 'interview-rating-actions');
    const highlightButton = document.createElement('button');
    const noteButton = document.createElement('button');
    for (const button of [highlightButton, noteButton]) {
      button.type = 'button';
      button.setAttribute('aria-describedby', title.id);
      actions.append(button);
    }
    noteButton.setAttribute('aria-haspopup', 'dialog');
    heading.append(element('span', uiText(ratings[rating.score]), 'interview-rating-label'), actions);

    const note = element('p', '', 'interview-saved-note');
    const error = element('p', '', 'interview-error');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    item.append(heading, title, element('p', rating.feedback), note, error);
    const row = {stage, criterion, item, title, feedback: rating.feedback, note, highlightButton, noteButton};
    reportCriteria.push(row);

    highlightButton.onclick = async () => {
      const highlighted = !highlightFor(row);
      if (await saveHighlight(row, highlighted, '', error)) {
        $('highlight-status').textContent = uiText(highlighted ? 'Пункт отмечен.' : 'Отметка снята.');
      }
    };
    noteButton.onclick = () => {
      if (noteButton.getAttribute('aria-disabled') === 'true') return;
      noteTarget = row;
      error.hidden = true;
      $('note-error').hidden = true;
      $('note-criterion').textContent = label;
      $('note-text').value = highlightFor(row)?.note ?? '';
      $('note-dialog').showModal();
      updateControls();
    };
    return item;
  }

  function showReport() {
    const report = session.report;
    $('overall').textContent = report.summary;
    $('score').textContent = report.score + ' / ' + report.max_score;
    $('priorities').replaceChildren(...report.priorities.map(priority => element('li', priority)));
    reportCriteria = [];
    $('highlights').open = false;
    $('highlight-status').textContent = '';
    $('results').replaceChildren(...guide.stages.map((stage, index) => {
      const result = report.stages[stage.id];
      const block = document.createElement('details');
      block.open = index === 0;
      block.append(element('summary', stage.title + ' · ' + result.score + ' / ' + result.max_score),
        element('p', result.summary, 'interview-feedback-text'));
      const criteria = document.createElement('ul');
      criteria.className = 'interview-ratings';
      for (const [id, label] of Object.entries(stage.criteria)) {
        criteria.append(ratingItem(stage, id, label, result.criteria[id]));
      }
      block.append(criteria, element('strong', uiText('Что улучшить')),
        element('p', result.next_step, 'interview-feedback-text'));
      return block;
    }));
    renderHighlights();
    $('transcript').replaceChildren(...guide.stages.map((stage, index) => {
      const section = document.createElement('section');
      const transcript = document.createElement('ol');
      transcript.className = 'interview-turns';
      transcript.append(...turnList(session.rounds[index]));
      section.append(element('h3', stage.title), element('p', stage.question), transcript);
      return section;
    }));
  }

  function renderDiscussion() {
    const turns = (session.discussion ?? []).flatMap(exchange => [
      {kind: 'question', text: exchange.question}, {kind: 'reply', text: exchange.reply}
    ]);
    $('discussion-turns').replaceChildren(...turnList(turns));
    $('discussion-question').value = getDraft('discussion');
  }

  function renderSession() {
    const stage = guide.stages[session.stage];
    const state = stateFor(session.stage);
    const lastStage = session.stage === guide.stages.length - 1;
    $('case-title').textContent = session.question.title;
    $('case-brief').textContent = session.question.brief;
    $('stages').replaceChildren(...guide.stages.map((step, index) => {
      const item = document.createElement('li');
      if (index === session.stage && !session.report) item.setAttribute('aria-current', 'step');
      item.append(element('strong', step.title, 'interview-step-title'));
      if (stateFor(index).done) item.append(element('span', uiText('Завершён'), 'interview-step-status'));
      return item;
    }));
    $('stage').hidden = Boolean(session.report);
    $('report').hidden = $('discussion').hidden = !session.report;
    const voiceSlot = $(session.report ? 'discussion-voice' : 'answer-voice');
    if (voiceSlot !== $('voice-controls').parentNode) voiceSlot.append($('voice-controls'));
    if (session.report) {
      showReport();
      renderDiscussion();
    } else {
      $('stage-title').textContent = stage.title;
      $('question').textContent = stage.question;
      $('turns').replaceChildren(...turnList(session.rounds[session.stage]));
      $('clarification-note').hidden = !state.canClarify;
      $('clarify').hidden = !state.canClarify;
      $('answer').hidden = state.done;
      const followUp = state.answerCount && !state.done;
      let label = followUp ? 'Уточнение {0} из {1}' : 'Ваш ответ';
      let placeholder = 'Введите решение как на интервью';
      if (state.canClarify) {
        label = 'Ваш ответ или уточняющий вопрос';
        placeholder = 'Введите ответ или уточняющий вопрос';
        if (followUp) label = 'Ответ на вопрос {0} из {1} или уточнение требований';
        if (state.done) label = placeholder = 'Ваш уточняющий вопрос';
      }
      $('response-label').textContent = uiText(label, state.answerCount, session.followups);
      $('response').placeholder = uiText(placeholder);
      $('response').value = getDraft();
      $('form').hidden = state.done && !state.canClarify;
      $('stage-actions').hidden = !state.done;
      $('next').hidden = lastStage;
      $('evaluate').hidden = !lastStage;
    }
    updateControls();
  }

  function sessionView(value) {
    session = value;
    lastSession = value.id;
    try { localStorage.setItem(lastKey, lastSession); } catch {}
    setLocation(lastSession);
    $('library').hidden = true;
    $('workspace').hidden = false;
    $('error').hidden = true;
    errorMessage();
    loadDiagram();
    renderSession();
    $(session.report ? 'report-title' : 'stage-title').focus();
  }

  async function start(event) {
    event.preventDefault();
    if (busy || !selected) return;
    const question = selected.id;
    const followups = Number($('followups').value);
    if (!startAttempt || startAttempt.question !== question || startAttempt.followups !== followups) {
      startAttempt = {id: crypto.randomUUID(), question, followups, materials_path: bank.path};
    }
    errorMessage();
    waiting('AI готовит кейс…');
    try {
      const result = await api('start', startAttempt);
      startAttempt = null;
      sessionView(result.session);
    } catch (error) {
      errorMessage(error);
    } finally {
      waiting();
    }
  }

  async function resume(id) {
    if (busy || !id) return;
    errorMessage();
    waiting('Открываем интервью…');
    try {
      const result = await api('get', {id});
      sessionView(result.session);
    } catch (error) {
      if (error.status === 404 && lastSession === id) {
        lastSession = '';
        try { localStorage.removeItem(lastKey); } catch {}
        $('resume').hidden = true;
      }
      errorMessage(error);
    } finally {
      waiting();
    }
  }

  async function mutate(action) {
    if (busy || diagramBusy || voice.active() || !session) return;
    const previous = session;
    const discussing = action === 'discuss';
    const kind = action === 'clarify' ? 'clarification' : action === 'answer' ? 'answer' : '';
    const input = discussing || Boolean(kind);
    const draft = discussing ? 'discussion' : previous.stage;
    const text = $(discussing ? 'discussion-question' : 'response').value.trim();
    if (input && !text) return;
    const payload = {id: previous.id, revision: previous.revision, ...(input ? {text} : {})};

    function display(value) {
      session = value;
      if (discussing) {
        renderHighlights();
        renderDiscussion();
        updateControls();
      } else renderSession();
    }

    errorMessage();
    waiting(action === 'review' ? 'AI оценивает всё интервью…' :
      action === 'next' ? 'Открываем интервью…' : 'AI готовит ответ…');
    try {
      const result = await api(action, payload);
      if (input) saveDraft(previous, draft, '');
      display(result.session);
      if (discussing) $('discussion-turns').lastElementChild?.focus();
      else if (session.report) $('report-title').focus();
      else if (action === 'next') $('stage-title').focus();
      else $('turns').lastElementChild?.focus();
    } catch (error) {
      let saved = false;
      if (error.status === 409) {
        try {
          const latest = (await api('get', {id: session.id})).session;
          if (latest.revision > previous.revision) {
            const recorded = latest.rounds[previous.stage][previous.rounds[previous.stage].length];
            saved = discussing ? latest.discussion?.[previous.discussion?.length ?? 0]?.question === text
              : Boolean(kind && recorded?.kind === kind && recorded.text === text);
            if (saved) saveDraft(previous, draft, '');
            display(latest);
          }
        } catch {}
      }
      if (!saved) errorMessage(error);
    } finally {
      waiting();
    }
  }

  async function init() {
    try {
      const [interviewGuide, questionBank] = await Promise.all([api('guide'), api('bank')]);
      guide = interviewGuide;
      setBank(questionBank);
      try { lastSession = localStorage.getItem(lastKey) || ''; } catch {}
      $('search').oninput = renderBank;
      $('category').onchange = renderBank;
      $('folder-open').onclick = openFolderPicker;
      $('folder-path').oninput = updateFolderControls;
      $('folder-path-form').onsubmit = event => {
        event.preventDefault();
        folderRequest('browse-folders', {path: $('folder-path').value});
      };
      $('folder-parent').onclick = () => folderRequest('browse-folders', {path: folderLocation.parent});
      $('folder-use').onclick = () => folderRequest('set-folder', {path: folderLocation.path});
      $('folder-reset').onclick = () => folderRequest('set-folder', {path: null});
      $('folder-cancel').onclick = () => $('folder-dialog').close();
      $('folder-dialog').oncancel = event => { if (folderBusy) event.preventDefault(); };
      $('source-guide').href = guide.sources.guide;
      $('source-operations').href = guide.sources.operations;
      $('response').maxLength = $('discussion-question').maxLength = guide.max_response_chars;
      $('response').oninput = () => {
        saveDraft(session, session.stage, $('response').value);
        updateControls();
      };
      $('discussion-question').oninput = () => {
        saveDraft(session, 'discussion', $('discussion-question').value);
        updateControls();
      };
      $('diagram-form').onsubmit = generateDiagram;
      $('diagram-download').onclick = downloadDiagram;
      for (const field of ['diagram-prompt', 'diagram-source']) {
        $(field).oninput = () => {
          saveDiagram();
          updateControls();
        };
      }
      $('start-form').onsubmit = start;
      $('resume').onclick = () => resume(lastSession);
      $('history').ontoggle = () => {
        if ($('history').open) loadHistory();
      };
      $('back').onclick = () => bankView();
      $('form').onsubmit = event => {
        event.preventDefault();
        mutate(event.submitter?.value || ($('answer').hidden ? 'clarify' : 'answer'));
      };
      $('open-discussion').onclick = () => $('discussion-question').focus();
      $('note-text').oninput = updateControls;
      $('note-cancel').onclick = () => $('note-dialog').close();
      $('note-dialog').oncancel = event => { if (busy) event.preventDefault(); };
      $('note-form').onsubmit = async event => {
        event.preventDefault();
        if ($('note-save').disabled) return;
        const note = $('note-text').value.trim();
        if (await saveHighlight(noteTarget, true, note, $('note-error'))) {
          $('note-dialog').close();
          $('highlight-status').textContent = uiText('Заметка сохранена.');
        }
      };
      $('discussion-form').onsubmit = event => {
        event.preventDefault();
        mutate('discuss');
      };
      $('next').onclick = () => mutate('next');
      $('evaluate').onclick = () => mutate('review');
      const requested = new URL(location.href).searchParams.get('session');
      $('library').hidden = false;
      renderBank();
      if (requested) await resume(requested);
    } catch (error) {
      errorMessage(error, true);
    } finally {
      $('load').hidden = true;
    }
  }

  init();
})();
