import { build } from 'vite';
import { readFile, writeFile } from 'node:fs/promises';

const local = process.argv.includes('--local');
const outDir = local ? 'dist-local' : 'dist';
const api = local ? 'http://127.0.0.1:8000' : 'https://recomendai-ashen.vercel.app';

await build({
  configFile: false,
  define: { __API_BASE__: JSON.stringify(api) },
  build: {
    outDir, emptyOutDir: true, target: 'chrome114',
    rollupOptions: {
      input: { dashboard: 'dashboard.html', background: 'src/background/index.ts' },
      output: { entryFileNames: '[name].js' },
    },
  },
});
await build({
  configFile: false,
  build: {
    outDir, emptyOutDir: false, target: 'chrome114',
    lib: { entry: 'src/content/index.ts', name: 'RecomendAICollector', formats: ['iife'], fileName: () => 'content.js' },
  },
});
const manifest = JSON.parse(await readFile('manifest.json', 'utf8'));
manifest.host_permissions = [api + '/*'];
if (local) manifest.name += ' (API local)';
await writeFile(outDir + '/manifest.json', JSON.stringify(manifest, null, 2) + '\n');
