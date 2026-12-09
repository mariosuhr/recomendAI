# Organização do backend

- `api/app.py`: ciclo de vida, carregamento do modelo e tratamento dos erros.
- `api/routes.py`: endpoints e validação dos parâmetros HTTP.
- `api/schemas.py`: schemas de resposta da API.
- `importers/`: leitura e validação dos arquivos enviados, sem dependência do FastAPI.
- `recommendation/`: catálogo, máscaras e inferência de fatoração em NumPy.
- `integrations/tmdb.py`: metadados externos e cache.
- `ml/`: preparação, treinamento, avaliação e construção dos bundles, fora do caminho das requisições.
- `errors.py`: exceção compartilhada pelos importadores e pela API.

Use `uvicorn recomendai.api:app` para iniciar a API. O pacote instala `recomendai-experiment`, `recomendai-export-factorization` e `recomendai-dataset`.

Para invocação direta por módulo, use os caminhos novos:

```bash
python -m recomendai.ml.experiment --help
python -m recomendai.ml.export --help
python -m recomendai.ml.build_mainstream --help
python -m recomendai.ml.enrich_catalog --help
```

`ml/serialization.py` permite ler modelos de treino locais confiáveis salvos com os nomes antigos dos módulos. O atendimento da API continua usando somente NPZ/JSON, sem carregar pickle.

Os relatórios e o código da integração MovieLens 100K estão na [tag histórica](https://github.com/mariosuhr/recomendAI/tree/archive-angular). A regressão numérica do item-item continua disponível quando o ZIP original é fornecido via `MOVIELENS_ZIP`.
