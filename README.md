# RecomendAI para Letterboxd

O RecomendAI é uma extensão para Chrome que recomenda filmes dentro do Letterboxd. Você escolhe um perfil público, coleta o histórico e gera recomendações personalizadas. A API usa as notas para ordenar os filmes e exclui os assistidos que conseguiu identificar.

[Baixar extensão v0.5.12](https://github.com/mariosuhr/recomendAI/releases/tag/v0.5.12) · [Testar com dados de exemplo](#experimentar-sem-conta) · [Documentação da API](https://recomendai-ashen.vercel.app/docs)

![Aba RecomendAI dentro de um perfil do Letterboxd, com uma grade de pôsteres dos filmes recomendados e controles de paginação](docs/images/extensao-recomendacoes.png)

<details>
<summary>Onde abrir os detalhes de um filme</summary>

Passe o mouse sobre um pôster ou use Tab para acessar os botões de detalhes e da página do filme no Letterboxd.

![Pôster de um filme recomendado com os botões de detalhes e de acesso ao Letterboxd visíveis](docs/images/extensao-acoes-filme.png)

</details>

## Instalar e usar

1. Baixe o ZIP na release e extraia os arquivos.
2. Em `chrome://extensions`, ative **Modo do desenvolvedor** e clique em **Carregar sem compactação**. Selecione a pasta extraída que contém `manifest.json`.
3. Abra um perfil público no Letterboxd e clique em **RecomendAI**, ao lado de **Network**. O ícone da extensão também abre o painel.
4. Clique em **Iniciar coleta de dados**. Ao concluir, escolha os filtros e clique em **Gerar recomendações**.

Você pode filtrar por gêneros, duração e volume de avaliações, além de excluir shows e extras classificados no catálogo. A extensão guarda a coleta no navegador por perfil e só envia as notas e a lista de assistidos quando você pede recomendações. [Guia da extensão](extension/README.md) · [Dados e permissões](extension/PRIVACIDADE.md)

<details>
<summary>Ver o painel de filtros avançados</summary>

![Painel com filtros de duração, volume de avaliações e gêneros, com Crime, Mystery e Thriller selecionados](docs/images/extensao-filtros.png)

</details>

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

## Arquitetura

A extensão usa TypeScript, Vite e Manifest V3. A API FastAPI recebe o histórico por ZIP ou CSVs, delega a geração de recomendações ao backend NumPy e consulta o TMDB para enriquecer os detalhes. Os metadados usam cache SQLite. A coleta, a persistência do navegador e as mensagens entre a interface e o worker ficam em módulos próprios. [Mapa do projeto](docs/estrutura.md)

## Como funciona o modelo de ML

O recomendador usa **fatoração de matrizes com 64 fatores latentes**, uma técnica de filtragem colaborativa que aprende padrões nas notas da comunidade. Cada filme recebe um vetor numérico. A partir das notas reconhecidas no histórico, a API calcula um vetor para o novo usuário e estima a afinidade com cada filme, considerando a média geral, os vieses de usuário e de filme e a interação entre os vetores. [Fatoração de matrizes](https://developers.google.com/machine-learning/recommendation/collaborative/matrix?hl=pt-br)

Esse cálculo é chamado de *fold-in*. Ele roda em CPU com NumPy e usa os vetores já aprendidos no treinamento com PyTorch. As avaliações com suporte entram no cálculo do perfil. Os filtros e a exclusão dos assistidos são aplicados aos candidatos que podem aparecer na resposta.

A fonte de dados reúne cerca de **141 milhões de avaliações de 263 mil usuários**, com aproximadamente 157 mil filmes. O recorte de 1965 em diante mantém **133.231 títulos**. O componente colaborativo exige pelo menos 20 notas no treino. Filmes com suporte menor recebem uma pontuação de referência por média suavizada. [Auditoria da fonte](reports/letterboxd2026/ratings_audit.json)

### Por que a fatoração

- **Popularidade regularizada** ordena os filmes pela média suavizada das notas.
- **Item-item** usa as relações entre os filmes que o usuário avaliou e os candidatos.
- **Fatoração de matrizes** aprende vetores de filmes e usuários a partir das avaliações.

O benchmark de tempo e memória levou ao uso de **20% dos usuários de treino** no item-item, com seus históricos completos. A popularidade e a fatoração usaram todo o treino. A fatoração obteve o maior NDCG@10 e o menor RMSE. O artefato medido ocupou **37,7 MiB**. O do item-item ocupou **81,2 MiB**. [Comparação dos modelos](reports/experiments/item20_comparison.md)

### Como os modelos foram avaliados

A divisão reservou **80% dos usuários para treino, 10% para validação e 10% para teste**, sem sobreposição. Na validação e no teste, 80% das notas de cada usuário formaram o contexto e 20% ficaram ocultas. Um filme oculto era considerado relevante quando tinha pelo menos quatro estrelas. A validação definiu as configurações antes do teste final, que comparou os modelos nos mesmos **26.306 usuários**, com o catálogo completo e sem amostragem de negativos.

| Modelo | Avaliações no treino | NDCG@10 ↑ | Recall@10 ↑ | RMSE ↓ |
| --- | ---: | ---: | ---: | ---: |
| Popularidade regularizada | 105,3 milhões | 0,010109 | 0,004023 | 0,8063 |
| Item-item | 21,1 milhões | 0,016374 | 0,003239 | 0,7714 |
| **Fatoração com 64 fatores** | **105,3 milhões** | **0,046649** | **0,008725** | **0,7566** |

O **NDCG@10** valoriza acertos nas primeiras posições, o **Recall@10** mede a fração de filmes relevantes recuperados entre os dez primeiros e o **RMSE** mede o erro das notas estimadas. O item-item teve cobertura de catálogo de **11,76%**, e a fatoração de **6,89%**. Os ganhos observados refletem tanto o algoritmo quanto o volume de treinamento.

Na confirmação do ajuste de inferência, uma parte separada da validação comparou as regularizações com os mesmos candidatos e pesos. O **NDCG@10 subiu 10,16%** e o **Recall@10 subiu 28,58%** para os candidatos elegíveis. Esses ganhos pertencem à validação. Os valores da tabela vêm do teste reservado anterior. [Confirmação Mainstream v3](reports/mainstream/foldin_confirmation_v3.md)

A base fornece avaliações sem data, o que limita análises temporais. A identificação dos filmes depende do catálogo e do que o histórico informa. A calibração das notas previstas continua pendente. O ranking preserva a pontuação bruta, e o campo `estimated_rating` usa a escala de 0,5 a 5.

## Testes e verificações

A suíte Python cobre importação ZIP e CSV, identificação pelos links do Letterboxd, exclusão de assistidos, filtros, diversidade de franquias, paridade do ranking e degradação quando os metadados estão indisponíveis. A suíte da extensão cobre formulários, parser de páginas, mensagens do worker, armazenamento e retomada da coleta, além da exibição dos cards.

Na última verificação, passaram **187 testes Python**, incluindo as regressões com o modelo treinado e com o MovieLens 100K, e **59 testes da extensão**. Os builds local e de produção passaram. A demonstração sintética retornou a mesma resposta com ZIP e com os CSVs separados. Um teste no Chromium abriu a extensão, coletou um perfil sintético, consultou a API local e recuperou o resultado ao recarregar o painel.

Para a suíte Python completa, use Python 3.12:

```bash
python -m pip install -e '.[test,data,ml]'
python -m pytest -q
```

Os testes com artefatos treinados usam os arquivos locais quando disponíveis. A regressão numérica do item-item pode ser ativada com `MOVIELENS_ZIP` apontando para o ZIP original do MovieLens 100K.

Para testar o cliente e gerar o pacote, use Node.js 24, npm e Python 3:

```bash
npm --prefix extension ci
npm --prefix extension test
npm --prefix extension run build:local
npm --prefix extension run package
```

Consulte o [fluxo de experimentos](scripts/README.md) e o [guia de deploy](docs/vercel.md) para os comandos de cada operação.

## Créditos

Dados de treino: [Letterboxd 140M Movies Ratings 2026](https://huggingface.co/datasets/titouann/letterboxd-140M-movies-ratings-2026), sob CC BY-NC 4.0. Metadados e imagens: [TMDB](https://www.themoviedb.org/).

This product uses the TMDB API but is not endorsed or certified by TMDB.
