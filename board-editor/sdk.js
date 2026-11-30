import React from 'react';
import {createRoot} from 'react-dom/client';
import {Excalidraw, MainMenu} from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
export {serializeAsJSON, exportToBlob, getSceneVersion} from '@excalidraw/excalidraw';

export function mountBoard(container, props) {
  const menu = React.createElement(MainMenu, null,
    ...['LoadScene', 'SaveToActiveFile', 'SaveAsImage', 'ClearCanvas'].map(name =>
      React.createElement(MainMenu.DefaultItems[name], {key: name})));
  createRoot(container).render(React.createElement(Excalidraw, props, menu));
}
