# RecomendAI para Letterboxd

O RecomendAI é uma extensão para Chrome que recomenda filmes dentro do Letterboxd. Você escolhe um perfil público, coleta o histórico e gera recomendações personalizadas. A API usa as notas para ordenar os filmes e exclui os assistidos que conseguiu identificar.

[Baixar extensão v0.5.12](https://github.com/mariosuhr/recomendAI/releases/tag/v0.5.12) · [Testar com dados de exemplo](#experimentar-sem-conta) · [Documentação da API](https://recomendai-ashen.vercel.app/docs)

## Instalar e usar

1. Baixe o ZIP na release e extraia os arquivos.
2. Em `chrome://extensions`, ative **Modo do desenvolvedor** e clique em **Carregar sem compactação**. Selecione a pasta extraída que contém `manifest.json`.
3. Abra um perfil público no Letterboxd e clique em **RecomendAI**, ao lado de **Network**. O ícone da extensão também abre o painel.
4. Clique em **Iniciar coleta de dados**. Ao concluir, escolha os filtros e clique em **Gerar recomendações**.

Você pode filtrar por gêneros, duração e volume de avaliações, além de excluir shows e extras classificados no catálogo. A extensão guarda a coleta no navegador por perfil e só envia as notas e a lista de assistidos quando você pede recomendações. [Guia da extensão](extension/README.md) · [Dados e permissões](extension/PRIVACIDADE.md)

## Experimentar sem conta

Os arquivos [`ratings.csv`](demo/ratings.csv) e [`watched.csv`](demo/watched.csv) contêm um histórico fictício de cinco avaliações e um filme adicional assistido. Na pasta do projeto, envie a amostra para o modelo hospedado:

```bash
curl -fsS https://recomendai-ashen.vercel.app/api/v1/recommendations \
  -F 'ratings_file=@demo/ratings.csv' \
  -F 'watched_file=@demo/watched.csv' \
  -F 'genres=Science Fiction' \
  -F 'limit=5'
```

Também é possível selecionar os dois arquivos no endpoint `POST /api/v1/recommendations` na [documentação interativa](https://recomendai-ashen.vercel.app/docs).

## Rodar a demonstração local

Em um clone limpo, use **Python 3.12** para gerar um catálogo pequeno com pesos sintéticos. A mesma API carrega o bundle gerado e aceita a amostra sem baixar o dataset de treino ou configurar o TMDB.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m demo.build_model
TMDB_READ_ACCESS_TOKEN= MODEL_DIR=artifacts/demo-synthetic \
  .venv/bin/python -m uvicorn recomendai.api:app --host 127.0.0.1 --port 8000
```

Em outro terminal, na raiz do projeto:

```bash
curl -fsS http://127.0.0.1:8000/api/v1/recommendations \
  -F 'ratings_file=@demo/ratings.csv' \
  -F 'watched_file=@demo/watched.csv' \
  -F 'limit=5'
```

O primeiro resultado do catálogo sintético é *Blade Runner 2049*. A API usa as cinco avaliações e exclui *Arrival*, registrado apenas entre os assistidos. O bundle gerado pode ser reutilizado em execuções futuras. Para experimentar o ranking treinado, use a API hospedada.

### Modelo treinado em execução local

Se você já tem o bundle `letterboxd-2026-mf64-64089fce-v1-mainstream-r1-v3`, aponte `MODEL_DIR` para a pasta com `model.npz` e `metadata.json`. Na inicialização, a API confere os hashes dos pesos e do catálogo. O [registro do bundle](reports/mainstream/bundle_build_v3.json) documenta os hashes esperados. Pesos e datasets ficam fora do Git. [Histórico técnico](docs/historico-tecnico.md) · [Guia de deploy](docs/vercel.md)

Para enriquecer os detalhes localmente, configure `TMDB_READ_ACCESS_TOKEN` no backend e gere o índice com `python scripts/build_movie_index.py` no ambiente `.[data]`, com o Parquet original disponível.

## Arquitetura e validação

A extensão usa TypeScript, Vite e Manifest V3. O backend usa FastAPI e NumPy para calcular o perfil do usuário a partir das avaliações e ordenar os candidatos. O TMDB fornece metadados enriquecidos, com cache SQLite na API. O treinamento e a avaliação offline ficam separados da inferência. [Mapa do backend](docs/estrutura.md)

A fatoração com 64 fatores obteve NDCG@10 de **0,046649**, frente a **0,010109** da popularidade e **0,016374** do item-item. A avaliação usou 26.306 usuários de teste, sem amostragem de negativos. O item-item usou 20% dos usuários de treino; a comparação registra essa diferença e as limitações da avaliação. [Comparação dos modelos](reports/experiments/item20_comparison.md) · [Validação Mainstream v3](reports/mainstream/foldin_confirmation_v3.md)

Para testar o cliente e gerar o pacote, use Node.js 24, npm e Python 3:

```bash
npm --prefix extension ci
npm --prefix extension test
npm --prefix extension run package
```

Para a suíte Python, instale `.[test,data,ml]` em um ambiente Python 3.12 e execute `python -m pytest -q`. As regressões com artefatos reais são opcionais. A [versão anterior com Angular](https://github.com/mariosuhr/recomendAI/tree/archive-angular) fica disponível no histórico do projeto.

## Créditos

Dados de treino: [Letterboxd 140M Movies Ratings 2026](https://huggingface.co/datasets/titouann/letterboxd-140M-movies-ratings-2026), sob CC BY-NC 4.0. Metadados e imagens: [TMDB](https://www.themoviedb.org/).

This product uses the TMDB API but is not endorsed or certified by TMDB.
