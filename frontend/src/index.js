import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { installUiScale } from './utils/uiScale';

installUiScale();   // default 67% look on desktop (see utils/uiScale.js)


const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);