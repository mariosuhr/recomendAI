# Organização do backend

- `api/app.py`: ciclo de vida, carregamento do modelo e tratamento dos erros.
- `api/routes.py`: endpoints e validação dos parâmetros HTTP.
- `api/schemas.py`: schemas de resposta da API.
- `importers/`: leitura e validação dos arquivos enviados, sem dependência do FastAPI.
- `recommendation/`: catálogo, máscaras e inferência NumPy; `legacy.py` mantém a opção MovieLens.
- `integrations/tmdb.py`: metadados externos e cache.
- `ml/`: preparação, treinamento, avaliação e construção dos bundles, fora do caminho das requisições.
- `errors.py`: exceção compartilhada pelos importadores e pela API.

O comando `uvicorn recomendai.api:app` e os endpoints foram preservados. Os scripts instalados (`recomendai-experiment`, `recomendai-export-factorization`, `recomendai-prepare` e `recomendai-dataset`) mantêm os nomes; reinstale o pacote após atualizar o projeto.

Para invocação direta por módulo, use os caminhos novos:

```bash
python -m recomendai.ml.experiment --help
python -m recomendai.ml.export --help
python -m recomendai.ml.build_mainstream --help
python -m recomendai.ml.enrich_catalog --help
```

`ml/serialization.py` permite ler modelos de treino locais confiáveis salvos com os nomes antigos dos módulos. O atendimento da API continua usando somente NPZ/JSON, sem carregar pickle.

Os relatórios históricos não foram alterados. Os verificadores de proveniência continuam exigindo os hashes registrados nos estudos: mover/alterar código não autoriza ignorar divergências nem substituir resultados antigos. O histórico técnico contém os nomes de módulos usados na época de cada execução.
