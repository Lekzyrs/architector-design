// Translate application copy before rendering any task or model content.
'use strict';
const uiLanguage = (() => {
  const key = 'architect.design.language';
  const url = new URL(location.href);
  const requested = url.searchParams.get('lang');
  // First visit: Russian for a browser that lists Russian, English for everyone else.
  let language = navigator.languages.some(tag => /^ru(-|$)/i.test(tag)) ? 'ru' : 'en';
  try { const saved = localStorage.getItem(key); if (saved === 'ru' || saved === 'en') language = saved; } catch {}
  if (requested === 'ru' || requested === 'en') {
    language = requested;
    try { localStorage.setItem(key, language); } catch {}
    url.searchParams.delete('lang');
    history.replaceState(history.state, '', url);
  }
  document.documentElement.lang = language;
  const selector = document.getElementById('ui-language');
  if (!selector) return language; // Only the home page and task list offer the choice: an open task is not reloaded mid-edit.
  selector.value = language;
  selector.onchange = () => {
    const next = new URL(location.href);
    next.searchParams.set('lang', selector.value);
    selector.value = language;
    location.assign(next); // Existing unsaved-change handlers can cancel navigation.
  };
  return language;
})();

function uiText(message, ...values) {
  const text = uiLanguage === 'en' && Object.hasOwn(window.englishMessages, message)
    ? window.englishMessages[message] : message;
  return values.length ? text.replace(/\{(\d+)\}/g, (_, i) => values[i]) : text;
}

if (uiLanguage === 'en') {
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode;
    const key = text.data.trim();
    if (Object.hasOwn(window.englishMessages, key)) text.data = text.data.replace(key, () => uiText(key));
  }
  for (const element of document.querySelectorAll('[aria-label], [title], [placeholder], input[value]')) {
    for (const attr of ['aria-label', 'title', 'placeholder', 'value']) {
      if (element.hasAttribute(attr)) element.setAttribute(attr, uiText(element.getAttribute(attr)));
    }
  }
}
