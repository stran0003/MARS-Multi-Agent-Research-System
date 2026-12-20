import { StrictMode, lazy, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import { PrefsProvider } from './prefs';

const Entry = new URLSearchParams(location.search).has('app-tool')
  ? lazy(() => import('./AppTools'))
  : lazy(() => import('./workbench/WorkbenchShell'));

createRoot(document.getElementById('root')!).render(
  <StrictMode><PrefsProvider><Suspense><Entry /></Suspense></PrefsProvider></StrictMode>,
);
