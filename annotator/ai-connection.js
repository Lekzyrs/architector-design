window.AIConnection = ({api, changed}) => {
  const services=[
    ['OpenAI','https://api.openai.com/v1'],['Anthropic','https://api.anthropic.com/v1'],
    ['Google Gemini','https://generativelanguage.googleapis.com/v1beta/openai'],['OpenRouter','https://openrouter.ai/api/v1'],
    ['DeepSeek','https://api.deepseek.com/v1'],['Groq','https://api.groq.com/openai/v1'],
    ['Ollama','http://localhost:11434/v1'],
  ];
  const el=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n;};
  const dialog=el('dialog');dialog.id='ai-setup';dialog.setAttribute('aria-labelledby','ai-setup-title');
  const heading=el('div');heading.className='dialog-heading';const title=el('h2',uiText('Подключить AI'));title.id='ai-setup-title';
  const close=el('button','×');close.setAttribute('aria-label',uiText('Закрыть настройку AI'));close.onclick=()=>dialog.close();heading.append(title,close);
  const note=el('p',uiText('Подключение действует для всех задач в Архитектор Дизайн. Материалы этапа передаются модели по вашему запросу.'));
  const fields=el('div');
  function field(label,id,type='text'){const l=el('label',label),i=el('input');i.id=id;i.type=type;l.append(i);fields.append(l);return i;}
  const service=el('select');service.id='ai-service';service.append(new Option(uiText('Другой адрес'),''),...services.map(([name,url])=>new Option(name,url)));
  const serviceLabel=el('label',uiText('Сервис'));serviceLabel.append(service);fields.append(serviceLabel);
  const base=field(uiText('Адрес API (с /v1)'),'ai-base-url');base.placeholder='http://localhost:11434/v1';
  const model=field(uiText('Название модели'),'ai-model-name');
  const key=field(uiText('API-ключ, если требуется'),'ai-api-key','password');key.autocomplete='off';
  const hint=el('p');hint.className='muted';fields.append(hint);
  const status=el('p');status.id='ai-setup-status';status.setAttribute('role','status');
  const actions=el('div');actions.className='project-actions';
  const save=el('button',uiText('Сохранить подключение'));save.className='primary';save.id='ai-save';
  const test=el('button',uiText('Сохранить и проверить API'));test.id='ai-test';
  let kept='',busy=false,loading=false,load=0;
  function describe(){
    const url=base.value.trim().replace(/\/+$/,''),cloud=url.startsWith('https://');
    service.value=services.some(s=>s[1]===url)?url:'';
    model.placeholder=cloud?uiText('Как в списке моделей сервиса'):uiText('Название установленной модели');
    hint.textContent=cloud?uiText('Нужен API-ключ из кабинета сервиса. Подписка ChatGPT или Claude его не заменяет.'):uiText('Для локальной модели ключ обычно не нужен.');
    // The server keeps the key only for the address it was saved with.
    key.placeholder=kept&&kept===url?uiText('Ключ сохранён локально'):'';
  }
  service.onchange=()=>{base.value=service.value;describe();(service.value?model:base).focus();};
  base.oninput=describe;
  function render(){
    for(const control of [service,base,model,key,save,test])control.disabled=busy||loading;
  }
  async function configure(checkAPI=false){
    if(busy||save.disabled)return;busy=true;render();status.textContent=checkAPI?uiText('Проверяем API…'):uiText('Сохраняем…');
    try{
      const saved=await api('/api/codex/configure',{provider:'compatible',base_url:base.value,model:model.value,api_key:key.value,keep_key:!!kept});
      // Configuration is saved before a connection test: clear the key even when that test fails.
      base.value=saved.base_url;
      kept=saved.has_key===true?saved.base_url:'';key.value='';describe();
      if(checkAPI){const result=await api('/api/codex/test',{});status.textContent=uiText('Модель ответила: «{0}». Можно использовать AI в задачах.',result.reply);}
      else{status.textContent=uiText('Подключение сохранено. Можно закрыть настройки.');}
      await changed();
    }catch(e){status.textContent=e.message;}
    finally{busy=false;render();status.scrollIntoView({block:'nearest'});}
  }
  save.onclick=()=>configure();test.onclick=()=>configure(true);
  actions.append(save,test);dialog.append(heading,note,fields,actions,status);document.body.append(dialog);describe();render();
  return {open:async()=>{
    if(dialog.open)return;const request=++load;status.textContent='';loading=true;dialog.showModal();render();
    try{const c=await api('/api/codex/config',{});if(request!==load)return;base.value=c.base_url||'';model.value=c.model||'';key.value='';kept=c.has_key?c.base_url:'';describe();}
    catch(e){status.textContent=e.message;}
    finally{if(request===load){loading=false;render();}}
  },isOpen:()=>dialog.open};
};
