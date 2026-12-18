// Runs only in the sandboxed preview frame. Never put diagram markup in the app DOM.
(() => {
  'use strict';
  mermaid.initialize({
    startOnLoad: false, securityLevel: 'strict', htmlLabels: false,
    flowchart: {htmlLabels: false}, suppressErrorRendering: true,
    maxTextSize: 12000, maxEdges: 400, fontFamily: 'Arial, sans-serif'
  });
  window.addEventListener('message', async event => {
    if (event.source !== parent || parent === window) return;
    const {source, id} = event.data;
    try {
      // Disallow per-diagram configuration, active content and external resources.
      if (/^\s*---|%%\{|<\/?[a-z]|(?:^|;)\s*(?:click|links?)\s|@\{[^{}]*\bimg\s*:/im.test(source)) throw Error();
      const {svg} = await mermaid.render('architecture', source);
      const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
      const root = doc.documentElement;
      if (root.localName !== 'svg' || root.querySelector('script,foreignObject,image,iframe,object,embed,animate,set,a') ||
          /@import|url\(\s*['"]?\s*(?!#)[^)]*(?:https?:|data:|\/\/)/i.test(svg)) throw Error();
      for (const element of [root, ...root.querySelectorAll('*')]) {
        for (const attr of element.attributes) {
          if (/^on/i.test(attr.name) || (attr.localName === 'href' && !attr.value.startsWith('#'))) throw Error();
        }
      }
      const {width, height} = root.viewBox.baseVal;
      if (!(width > 0 && height > 0)) throw Error();
      root.style.removeProperty('max-width');
      root.setAttribute('width', Math.ceil(width));
      root.setAttribute('height', Math.ceil(height));
      parent.postMessage({id, svg: new XMLSerializer().serializeToString(root)}, '*');
    } catch {
      parent.postMessage({id, error: true}, '*');
    }
  });
  parent.postMessage({ready: true}, '*');
})();
