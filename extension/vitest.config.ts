import { defineConfig } from 'vitest/config';
export default defineConfig({ define: { __API_BASE__: JSON.stringify('https://recomendai-ashen.vercel.app') }, test: { environment: 'jsdom', include: ['tests/**/*.test.ts'] } });
