# Organização do projeto

## Backend

- `api/app.py`: ciclo de vida, carregamento do modelo e tratamento dos erros.
- `api/routes.py`: contrato HTTP, formulários multipart e ciclo de vida dos arquivos enviados.
- `api/schemas.py`: schemas de resposta da API.
- `importers/`: leitura e validação dos arquivos enviados, sem dependência do FastAPI.
- `recommendation/letterboxd.py`: coordena a importação do histórico, a validação dos filtros e a geração de recomendações.
- `recommendation/factorization.py`: carrega os pesos, identifica os filmes do histórico, calcula afinidades e monta o ranking.
- `recommendation/candidate_policy.py`: padrões de descoberta e filtros aplicados ao catálogo.
- `integrations/tmdb.py`: metadados externos e cache.
- `ml/`: preparação, treinamento, avaliação e construção dos bundles, fora do caminho das requisições.
- `errors.py`: exceção compartilhada pelos importadores e pela API.

`ml/serialization.py` permite ler modelos de treino locais confiáveis salvos com os nomes antigos dos módulos. O atendimento da API continua usando somente NPZ/JSON, sem carregar pickle.

Os relatórios e o código da integração MovieLens 100K estão na [tag histórica](https://github.com/mariosuhr/recomendAI/tree/archive-angular). A regressão numérica do item-item continua disponível quando o ZIP original é fornecido via `MOVIELENS_ZIP`.

## Extensão Chrome

- `extension/src/background/` contém o worker, o despacho de mensagens, a coordenação da coleta e o armazenamento por perfil.
- `extension/src/collection/` interpreta páginas e define os estados da coleta.
- `extension/src/content/` integra o painel ao Letterboxd e lê as páginas abertas durante a coleta.
- `extension/src/api/` contém os clientes de recomendações e metadados. `extension/src/ui/` contém os componentes do painel.

## Fluxos de trabalho

- Para executar a API local e carregar a amostra, siga o [README](../README.md#rodar-a-demonstração-local).
- Para instalar e usar a extensão, consulte o [guia da extensão](../extension/README.md).
- Para preparar e validar o pacote de produção, siga o [guia de deploy](vercel.md).
- Para rodar os experimentos ou retomar avaliações, siga o [guia de experimentos](../scripts/README.md).
