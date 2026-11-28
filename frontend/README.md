# RecomendAI — frontend Angular

Consulte o README da raiz para configurar a API, o token TMDB e gerar o índice de metadados.

```bash
npm ci
npm start
```

Abra http://127.0.0.1:4200. Backend em http://127.0.0.1:8000; `proxy.conf.json` encaminha as chamadas. Pare com Ctrl+C.

```bash
npm test -- --watch=false
npm run build
```

Nenhuma credencial deve ser colocada no frontend. Angular standalone, Reactive Forms e Signals; importação Letterboxd ZIP/CSV, recomendações e metadados separados pelo serviço API. Históricos permanecem apenas durante a sessão. O token do TMDB é configurado no backend. Build em `dist/frontend/browser`.
