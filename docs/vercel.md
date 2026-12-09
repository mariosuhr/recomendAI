# Deploy na Vercel

Produção: https://recomendai-ashen.vercel.app

O projeto `recomendai`, na equipe `mario-henrique-suhrs-projects`, hospeda a API FastAPI que a extensão consulta. A interface roda no Chrome. A função usa Python 3.12 e o mesmo bundle do modelo validado localmente.

## Preparar e publicar

Na raiz do repositório, com o ambiente Python configurado e npm disponível para executar a CLI da Vercel:

```bash
.venv/bin/python scripts/prepare_vercel.py --force
npx --yes vercel@68 deploy .deploy/vercel --project recomendai --scope mario-henrique-suhrs-projects --prod --skip-domain --yes
```

Faça `npx --yes vercel@68 login` se a sessão estiver expirada. O script exige o bundle `artifacts/letterboxd-factorization-mainstream-v3` e o índice `.data/movie-index.json`. `--force` substitui somente o pacote gerado em `.deploy/vercel/`.

O pacote contém o código de inferência, os pesos e os metadados comprimidos. A função descomprime o modelo para `/tmp` durante a inicialização e usa esse diretório para o cache temporário do TMDB. O bundle do modelo fica na função.

Verifique `/health`, `/api/v1/genres`, um envio sintético para `/api/v1/recommendations` e um detalhe em `/api/v1/movies/{slug}` no URL do novo deployment. A raiz `/` deve responder 404. Depois promova o deployment com `npx --yes vercel@68 promote <url-do-deployment> --scope mario-henrique-suhrs-projects --yes`.

O deploy é feito pelo pacote local. Um push no GitHub não dispara automaticamente outra publicação, porque os artefatos do modelo não estão no repositório. Não vincule um build automático apenas ao Git sem antes definir como ele obterá esses artefatos.

## Configuração

`TMDB_READ_ACCESS_TOKEN` está configurado como segredo de produção na Vercel, sem valor no código ou nos arquivos gerados. As imagens são servidas pelo CDN do TMDB. Novas alterações em variáveis de ambiente exigem um novo deployment.

A entrada `deployment/vercel_app.py` configura os caminhos do modelo e cache antes de importar a aplicação. A versão local continua usando `uvicorn recomendai.api:app`; ela não depende desses arquivos gerados.

## Limites e validação

A extensão limita os arquivos a **4 MB por envio, somados**, para deixar margem ao limite de corpo das [Vercel Functions](https://vercel.com/docs/functions/limitations). A API local aceita arquivos maiores dentro dos limites de cada endpoint.

A primeira requisição da API pode demorar mais pela inicialização do modelo. A extensão guarda as coletas por perfil no navegador.

O [relatório histórico de deploy](https://github.com/mariosuhr/recomendAI/blob/archive-angular/reports/deployment/vercel.json) registra a implantação que também servia a interface Angular.
