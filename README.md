# RecomendAI

RecomendAI é uma aplicação que recomenda filmes a partir do seu gosto. Você importa o histórico exportado do Letterboxd, e o sistema usa suas avaliações para encontrar títulos que combinam com você e que ainda não foram identificados como assistidos.

O projeto combina uma interface Angular, uma API FastAPI e um modelo de filtragem colaborativa treinado com avaliações da comunidade. O TMDB complementa as recomendações com pôsteres, sinopses e informações dos filmes.

![Página inicial do RecomendAI, com importação do histórico Letterboxd e filtros de descoberta](docs/images/pagina-inicial.png)

Demonstração online: **[recomendai-ashen.vercel.app](https://recomendai-ashen.vercel.app)**.

## Funcionalidades

- Importação do ZIP completo do Letterboxd ou de `ratings.csv` e `watched.csv`.
- Recomendações personalizadas, com exclusão dos filmes assistidos identificados.
- Até cinco páginas de resultados, com a quantidade escolhida por página.
- Grade com pôsteres e detalhes de sinopse, direção, elenco, gêneros e duração.
- Filtros de duração, quantidade mínima e máxima de avaliações, gêneros e exclusão de shows e extras identificados.
- Perfis de descoberta personalizados salvos no navegador, sem armazenar o histórico importado.
- Indicadores de cobertura do histórico e avisos sobre filmes não reconhecidos.
- Interface responsiva com tema escuro e links para Letterboxd e TMDB.

O histórico enviado não é armazenado permanentemente pela aplicação. A integração atual usa arquivos exportados; importação por perfil e outras plataformas ficam para etapas futuras.

![Detalhes de um filme recomendado, com pôster, sinopse, elenco e avaliações](docs/images/detalhes-filme.png)

## Como utilizar

### Importar seu histórico

Com a aplicação em execução:

1. Exporte seus dados no Letterboxd, em **Settings → Import \& Export → Export your data**.
2. Abra a [demonstração online](https://recomendai-ashen.vercel.app) ou **http://127.0.0.1:4200** na execução local e envie o ZIP recebido. Se preferir, selecione os CSVs separadamente: `ratings.csv` é obrigatório; `watched.csv` é opcional e permite excluir também assistidos sem nota.
3. Escolha a quantidade de filmes por página e o perfil de descoberta. Use as opções avançadas para personalizar os filtros.
4. Clique em **Descobrir meus próximos filmes** e abra os cards para consultar os detalhes.

O perfil **Mainstream** usa duração mínima de 60 minutos, pelo menos 10 mil avaliações globais no snapshot do Letterboxd e exclusão de shows e extras identificados. **Sem filtros padrão** remove esses cortes, mas continua limitado ao catálogo do modelo. A classificação dos tipos de conteúdo é parcial.

Para reutilizar uma configuração, ajuste os filtros e clique em **Criar perfil** em “Prepare sua sessão”. Dê um nome e salve; depois selecione o perfil na lista de perfis salvos. É possível excluir um perfil sem alterar os filtros atuais. São permitidos até 20 perfis por navegador, armazenados em `localStorage`; eles não são sincronizados entre dispositivos.

Nas opções avançadas, o máximo de avaliações usa a **quantidade de notas globais do snapshot do Letterboxd**, não a nota média. Deixe-o vazio para não limitar; quando preenchido, ele deve ser maior ou igual ao mínimo. Gêneros selecionados aceitam filmes de **qualquer um** deles; sem seleção, todos são aceitos. Esses filtros atuam antes da escolha do top-k, sem reduzir o histórico utilizado para personalização.

Na demonstração online, os arquivos juntos podem ter até **4 MB** por envio. Para históricos maiores, use a execução local, que aceita ZIPs de até 50 MiB e CSVs de até 10 MiB cada. A exclusão de assistidos depende da identificação dos filmes; consulte os avisos de importação.

### Executar localmente

Requisitos: **Python 3.12**, **Node.js 24.15+ na série 24**, npm e os artefatos do modelo.

> Os pesos e datasets não estão versionados no Git. Nesta máquina, o bundle já está em `artifacts/letterboxd-factorization-mainstream-v3/`. Em outra instalação, disponibilize o bundle completo (`model.npz` e `metadata.json`) nesse caminho ou configure `MODEL_DIR`. Apenas clonar o código não disponibiliza um modelo treinado. Após atualizar a estrutura de pacotes, reinstale com `.venv/bin/pip install -e .` para atualizar os comandos instalados.

Na raiz do projeto, instale as dependências:

```
python3.12 -m venv .venv
.venv/bin/pip install -e .
npm --prefix frontend ci
```

Para carregar imagens e detalhes completos, obtenha um **API Read Access Token** nas [configurações do TMDB](https://www.themoviedb.org/settings/api). Configure-o no mesmo terminal em que iniciará o backend:

```
read -rs -p 'Token de leitura TMDB: ' TMDB_READ_ACCESS_TOKEN
export TMDB_READ_ACCESS_TOKEN
echo

.venv/bin/python -m uvicorn recomendai.api:app --host 127.0.0.1 --port 8000 --workers 1
```

Ao digitar ou colar o token, nada aparece na tela: isso é esperado. Pressione Enter para concluir. O token fica no backend; arquivos `.env` não são carregados automaticamente. Sem token, a aplicação continua funcionando com dados locais e imagens substitutas.

O enriquecimento também requer o índice de IDs TMDB em `.data/movie-index.json`, já preparado nesta máquina. Para gerá-lo a partir do Parquet original do dataset:

```
.venv/bin/pip install -e '.[data]'
.venv/bin/python scripts/build_movie_index.py
```

Em outro terminal, na raiz do projeto, inicie o frontend:

```
npm --prefix frontend start
```

Abra **http://127.0.0.1:4200**. Para parar, pressione **Ctrl+C** no terminal de cada serviço. Se já houver uma versão antiga do backend em execução, encerre-a antes de iniciar a atual.

A API mantém `limit` entre 1 e 50 e aceita `pages` entre 1 e 5 (padrão 1). Ela retorna até `limit × pages` recomendações ordenadas em uma única resposta. O frontend solicita cinco páginas e divide essa lista localmente, carregando metadados somente da página visível. Quando há poucos candidatos, a última página pode ser menor e páginas vazias não são exibidas.

A documentação interativa da API fica em **http://127.0.0.1:8000/docs**. A preparação do modelo e os registros de experimentos estão no [histórico técnico](docs/historico-tecnico.md).

## Como funciona o modelo de ML

O recomendador usa **[fatoração de matrizes](https://developers.google.com/machine-learning/recommendation/collaborative/matrix?hl=pt-br) com 64 fatores latentes**, uma técnica de filtragem colaborativa. Ele aprende padrões nas notas dadas por diferentes usuários, sem depender de gêneros ou sinopses para calcular a afinidade.

Cada filme recebe uma representação numérica compacta. Quando um novo histórico chega, o sistema calcula um perfil para aquele usuário com base nas notas reconhecidas, combina esse perfil com os fatores dos filmes e ordena os candidatos pela pontuação prevista. A previsão considera a média geral, tendências de avaliação do usuário e do filme e a afinidade entre seus fatores.

Essa etapa calcula o perfil do novo usuário sem retreinar o modelo completo. A API executa a inferência em CPU com NumPy; a GPU foi usada nos experimentos de treinamento. Os filtros de saída não removem avaliações do histórico usado para personalizar o perfil.

A fonte principal é o [Letterboxd 140M Ratings 2026](https://huggingface.co/datasets/titouann/letterboxd-140M-movies-ratings-2026), com aproximadamente **141 milhões de avaliações, 263 mil usuários e 157 mil filmes**. O recorte do projeto mantém filmes de **1965 em diante**, com um catálogo de **133.231 títulos**. O componente colaborativo exige ao menos 20 notas no treino; filmes sem esse suporte usam uma média suavizada como alternativa.

### Por que escolhi a fatoração?

Comparei três referências antes de conectar o modelo à API:

- **Popularidade regularizada:** recomenda filmes com boas médias suavizadas, sem aprender o gosto individual.
- **Item-item:** recomenda a partir das relações entre os filmes avaliados pelo usuário e os demais títulos.
- **Fatoração de matrizes:** aprende representações compartilhadas de usuários e filmes a partir das avaliações.

Um benchmark de tempo e memória foi executado antes dos treinos. O item-item exato com todos os dados ultrapassaria o tempo definido; sua construção foi otimizada e avaliada com **20% dos usuários de treino**, preservando seus históricos completos. Popularidade e fatoração usaram todo o treino.

A fatoração foi escolhida por entregar o melhor ranking e o menor erro de previsão no experimento, com uma representação compacta e adequada à inferência na API. O artefato medido tinha cerca de **37,7 MiB**, contra **81,2 MiB** do item-item.

### Como avaliei a escolha

A divisão foi de **80% dos usuários para treino, 10% para validação e 10% para teste**, sem usuários compartilhados entre as partições. Para usuários de validação e teste, 80% das notas formaram o contexto e 20% ficaram ocultas para avaliação. Notas ocultas de pelo menos quatro estrelas foram consideradas relevantes.

As configurações foram selecionadas pela validação e congeladas antes da avaliação final. O teste comparou os modelos nos mesmos **26.306 usuários**, usando o catálogo completo, sem amostragem de negativos:

| Modelo | Avaliações no treino | NDCG@10 ↑ | Recall@10 ↑ | RMSE ↓ |
| --- | ---: | ---: | ---: | ---: |
| Popularidade | 105,3 milhões | 0,010109 | 0,004023 | 0,8063 |
| Item-item | 21,1 milhões | 0,016374 | 0,003239 | 0,7714 |
| **Fatoração — 64 fatores** | **105,3 milhões** | **0,046649** | **0,008725** | **0,7566** |

**NDCG@10** mede a qualidade da ordem das dez primeiras recomendações, valorizando acertos nas primeiras posições. **Recall@10** mede a fração dos filmes relevantes ocultos recuperada nessa lista. **RMSE** mede o erro na previsão das notas. Essas métricas não representam uma porcentagem geral de acurácia.

A fatoração também venceu o ranking nas três faixas de tamanho de histórico avaliadas. O item-item, por outro lado, teve maior cobertura do catálogo: **11,76%**, contra **6,89%** da fatoração. Como os volumes de treinamento foram diferentes, a vantagem observada combina algoritmo e quantidade de dados; não demonstra que toda a diferença venha do algoritmo.

Depois da seleção, ajustei a regularização do cálculo do perfil de novos usuários e confirmei a política mainstream em uma parte separada da validação, preservando os pesos. Nessa comparação com os mesmos candidatos, o NDCG@10 aumentou **10,16%** e o Recall@10, **28,58%**. Essa etapa não reutilizou o teste nem equivale a um novo resultado independente de teste.

Os detalhes e resultados reproduzíveis estão na [comparação dos três modelos](reports/experiments/item20_comparison.md) e na [confirmação do ajuste de inferência](reports/mainstream/foldin_confirmation_v3.md).

### Limitações atuais

O dataset reflete uma coleta de páginas públicas, com predominância de notas do diário e sem datas das avaliações. Filmes ausentes da base não recebem uma representação colaborativa, e títulos ambíguos podem não ser identificados na importação.

As previsões de nota ainda não estão calibradas e podem ultrapassar a escala antes de serem limitadas. Por isso, a interface destaca a ordem de afinidade e as notas públicas com suas fontes; a estimativa experimental fica nas informações do modelo.

## Tecnologias e verificações

**Frontend:** Angular, TypeScript e SCSS. **Backend:** Python, FastAPI e NumPy. **Treinamento:** PyTorch. **Dados e metadados:** Parquet, TMDB e cache SQLite.

Além da avaliação offline, os testes cobrem importação, identificação de filmes, exclusão de assistidos, filtros, integração HTTP e falhas de metadados. ZIP e CSVs equivalentes foram comparados com o mesmo histórico e produziram respostas idênticas. O frontend possui testes de formulário e interação do diálogo.

Para testar o frontend e gerar o build:

```
npm --prefix frontend test -- --watch=false
npm --prefix frontend run build
```

Para a suíte Python completa, use um ambiente com as dependências opcionais de teste, dados e ML, como `.venv-ml` nesta máquina:

```
.venv-ml/bin/python -m pytest -q
```

## Organização do projeto

| Pasta | Conteúdo |
| --- | --- |
| `frontend/` | Aplicação Angular e seus testes. |
| `recomendai/api/` | Inicialização FastAPI, rotas HTTP e schemas de entrada/saída. |
| `recomendai/importers/` | Leitura dos CSVs e do ZIP do Letterboxd. |
| `recomendai/recommendation/` | Inferência, catálogo e filtros dos candidatos. |
| `recomendai/integrations/` | Consulta e cache de metadados do TMDB. |
| `recomendai/ml/` | Preparação dos dados, treinamento, avaliação e exportação dos modelos. |
| `tests/` | Testes Python. |
| [scripts/](scripts/README.md) | Comandos auxiliares de dados e avaliação. |
| [reports/](reports/README.md) | Resultados e evidências das execuções. |
| `docs/` | Documentação técnica e histórico de decisões. |
| `deployment/` | Entrada específica da hospedagem Vercel. |

Datasets (`.data/`), modelos (`artifacts/`), execuções (`experiments/`), ambientes e caches são locais e ficam fora do versionamento. Configurações específicas do Angular ficam em `frontend/`. O [mapa do backend](docs/estrutura.md) detalha as responsabilidades e os comandos de ML atuais.

O [guia de deploy na Vercel](docs/vercel.md) explica a geração do pacote de produção e as diferenças da versão hospedada.

## Créditos

Dataset de avaliações: [titouann/letterboxd-140M-movies-ratings-2026](https://huggingface.co/datasets/titouann/letterboxd-140M-movies-ratings-2026), distribuído sob **CC BY-NC 4.0**; consulte os termos da fonte antes de reutilizá-lo. Metadados e imagens: **TMDB**.

This product uses the TMDB API but is not endorsed or certified by TMDB.

