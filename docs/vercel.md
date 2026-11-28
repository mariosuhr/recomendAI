# Deploy na Vercel

Produção: https://recomendai-ashen.vercel.app

O projeto `recomendai`, na equipe `mario-henrique-suhrs-projects`, serve o Angular pelo CDN e a API FastAPI por uma função Python 3.12. Usa o plano Hobby, sem domínio próprio. O modelo é o mesmo bundle validado localmente; não há treinamento no servidor.

## Preparar e publicar

Na raiz do repositório, com Node e o ambiente Python configurados:

```bash
npm --prefix frontend ci
npm --prefix frontend run build -- --configuration production,vercel
.venv/bin/python scripts/prepare_vercel.py --force
npx --yes vercel@68 deploy .deploy/vercel --project recomendai --scope mario-henrique-suhrs-projects --prod --yes
```

Faça `npx --yes vercel@68 login` se a sessão estiver expirada. O script exige o bundle `artifacts/letterboxd-factorization-mainstream-v3`, o índice `.data/movie-index.json` e o build Angular. `--force` substitui somente o pacote gerado em `.deploy/vercel/`.

O pacote contém apenas o código de inferência, arquivos estáticos, pesos e metadados comprimidos. Datasets de treino, experimentos, ambientes, logs, relatórios e credenciais não são enviados. A função descomprime o modelo para `/tmp` durante a inicialização; o cache TMDB também é temporário. Os arquivos do modelo não são publicados no CDN.

O deploy é feito pelo pacote local. Um push no GitHub não dispara automaticamente outra publicação, porque os artefatos do modelo não estão no repositório. Não vincule um build automático apenas ao Git sem antes definir como ele obterá esses artefatos.

## Configuração

`TMDB_READ_ACCESS_TOKEN` está configurado como segredo de produção na Vercel, sem valor no código ou nos arquivos gerados. As imagens são servidas pelo CDN do TMDB. Novas alterações em variáveis de ambiente exigem um novo deployment.

A entrada `deployment/vercel_app.py` configura os caminhos do modelo e cache antes de importar a aplicação. A versão local continua usando `uvicorn recomendai.api:app`; ela não depende desses arquivos gerados.

## Limites e validação

A configuração Angular `vercel` limita os arquivos a **4 MB por envio, somados**, para deixar margem ao limite padrão de corpo das [Vercel Functions](https://vercel.com/docs/functions/limitations). Arquivos maiores podem ser usados localmente. Não foi ativado nenhum recurso pago para ampliar esse limite.

A primeira requisição da API pode demorar mais pela inicialização do modelo. O histórico importado continua sem persistência; os perfis de descoberta permanecem no `localStorage` do navegador.

O relatório [reports/deployment/vercel.json](../reports/deployment/vercel.json) registra a validação pública: página e assets, health, ZIP e CSVs equivalentes, 50 recomendações, detalhes e pôsteres reais. A consulta HTTP de `/model/model.npz` retornou 404. A verificação foi HTTP, sem revisão visual automatizada em navegador.
