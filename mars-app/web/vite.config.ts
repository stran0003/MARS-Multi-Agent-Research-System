import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

const backend = process.env.MARS_APP_BACKEND ?? 'http://127.0.0.1:8020';

// Only ship the original panorama's drawing code. Keep the standalone viewer,
// controls and its HTTP client out of the workbench bundle.
function panorama(): Plugin {
  const source = fileURLToPath(new URL('../server/mars_app/sysview/flow.html', import.meta.url));
  const id = 'virtual:mars-panorama';
  return {
    name: 'mars-panorama',
    resolveId(name) { if (name === id) return '\0' + id; },
    load(name) {
      if (name !== '\0' + id) return;
      this.addWatchFile(source);
      const html = readFileSync(source, 'utf8');
      function section(start: string, end: string) {
        const from = html.indexOf(start);
        const to = html.indexOf(end, from);
        if (from < 0 || to < 0) throw new Error('Panorama template missing ' + start);
        return html.slice(from, to);
      }
      const style = section('<style>', '</style>');
      const layout = section('const NS=', '// ---------- 数据') + section('const NODE_NAME=', 'const KIND_NAME=') +
        section('const ASM_RANK=', 'function asmDraw');
      return 'export const style=' + JSON.stringify(style) + ',layout=' + JSON.stringify(layout);
    },
  };
}

export default defineConfig({
  plugins: [react(), panorama()],
  server: { host: '127.0.0.1', port: 5180, proxy: { '/api': backend, '/v1': backend } },
  build: { emptyOutDir: true },
});
