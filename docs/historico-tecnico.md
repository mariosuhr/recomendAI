# Histórico técnico do RecomendAI

Registro preservado da documentação anterior. Contém etapas históricas e comandos de experimentos; afirmações sobre o modelo ativo podem corresponder ao momento de cada etapa. Para uso atual, consulte o [README](../README.md). Execute comandos de preparação apenas em ambientes e diretórios adequados, preservando os artefatos existentes.

Após a reorganização por responsabilidade, os comandos diretos de módulos mudaram. Consulte o [mapa da estrutura atual](estrutura.md); os comandos abaixo foram preservados como histórico.

---

# RecomendAI — Angular e API de recomendações

Aplicação local Angular com API Python/FastAPI que importa avaliações exportadas do Letterboxd e usa a fatoração de matrizes selecionada no experimento Letterboxd 2026 (64 fatores). Não há scraping, navegação automatizada, consulta de perfil, Playwright ou acesso aos links encontrados nos CSVs.

## Instalar e executar

Python 3.12. O bundle padrão desta máquina está em `artifacts/letterboxd-factorization-mainstream-v3/` (NumPy + JSON). A API os carrega uma vez na inicialização e executa a inferência em CPU, sem PyTorch, GPU, base de notas ou treinamento por requisição.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
uvicorn recomendai.api:app --host 127.0.0.1 --port 8000 --workers 1
```

Depois de atualizar de uma versão anterior, reinstale o pacote com `pip install -e '.[test]'` e reinicie seu servidor. O padrão é a fatoração com catálogo enriquecido, perfil mainstream e regularização de inferência validada. O bundle original permanece em `artifacts/letterboxd-factorization/`; o legado MovieLens pode ser selecionado explicitamente por `MODEL_DIR=artifacts`. Para encerrar o servidor iniciado acima, pressione **Ctrl+C** no terminal. O servidor não foi deixado em execução após a validação desta entrega.

Para reproduzir o bundle, use o ambiente de dados/ML (`.[test,data,ml]`) e os mesmos artefatos locais do estudo. São duas etapas, sem novo treinamento:

```bash
.venv-ml/bin/python -m recomendai.export_factorization --root experiments/letterboxd-v2-item20 --output artifacts/letterboxd-factorization
.venv-ml/bin/python -m recomendai.build_mainstream --allow-policy-revision
```

A primeira etapa exporta o modelo selecionado. A segunda cruza o catálogo por slug, preserva a ordem dos filmes e copia `model.npz` byte a byte para um **novo** diretório. Ela confere a seleção v2 e a confirmação da política final v3, com origem e hashes explicitamente vinculados, a separação dos episódios de validação, os hashes do catálogo, código, máscara e pesos e os resultados de confirmação antes de registrar `fold_in_reg=1.0` e sua proveniência. Não altera a regularização de treino, `reg=0.0001`. Os caminhos padrão são o bundle original, `experiments/letterboxd-v1/data/catalog.parquet` e os relatórios/máscara em `reports/mainstream/`.

Ambas as etapas recusam sobrescrever uma saída existente. Nesta máquina os bundles já existem: reutilize-os ou escolha diretórios novos com `--output`; no segundo comando, `--source` deve apontar para o bundle da primeira etapa. Para servir outra saída, configure `MODEL_DIR`. O comando técnico `recomendai.enrich_catalog` enriquece somente metadados; isoladamente, ele não aplica a regularização de inferência validada e não reproduz esta versão servida.

Em outra máquina, a API precisa apenas das suas dependências e do bundle completo (`model.npz` e `metadata.json`), ignorado pelo Git. Não precisa de PyArrow, checkpoint ou dataset para servir. A exportação usa somente o pickle local confiável do experimento; a API lê NPZ com `allow_pickle=False` e JSON e confere os checksums dos pesos e do catálogo.

Versão padrão: **`letterboxd-2026-mf64-64089fce-v1-mainstream-r1-v3`**. Os pesos selecionados são os mesmos do bundle original. `GET /health` informa versão, algoritmo, 133.231 filmes no catálogo e 118.961 filmes com suporte colaborativo; essa última contagem não é a quantidade de candidatos após os filtros. `MODEL_THREADS` controla as threads de álgebra linear (padrão 8; intervalo 1–64).

Playwright e Chromium não são necessários. Os uploads não provocam consultas de rede aos links dos filmes.

## Exportar e importar

No Letterboxd, exporte seus dados pela opção de exportação em Settings/Data: [exportação oficial](https://letterboxd.com/user/exportdata/). Extraia o ZIP e localize:

- **ratings.csv**: obrigatório, com as notas.
- **watched.csv**: opcional, para excluir também filmes assistidos sem avaliação.

Abra http://127.0.0.1:8000/docs e use `POST /api/v1/recommendations`. Clique em **Try it out**, selecione `ratings_file`, opcionalmente `watched_file`, informe `limit` (padrão 10, entre 1 e 50) e execute.

O endpoint agora recebe **multipart/form-data**, substituindo o JSON com `profile_url`. Não defina manualmente o cabeçalho Content-Type; Swagger, curl e os clientes de upload geram o boundary.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/recommendations \
  -F 'ratings_file=@/caminho/ratings.csv' \
  -F 'watched_file=@/caminho/watched.csv' \
  -F 'limit=10'
```

Omita `watched_file` se não quiser enviá-lo. Nesse caso, a resposta inclui um aviso: filmes assistidos sem nota, ausentes de `ratings.csv`, poderão ser recomendados.

### Perfis de candidatos

O mesmo endpoint aceita os campos opcionais abaixo, em multipart. Omiti-los usa `mainstream`:

| Campo | Mainstream | Unrestricted | Limites da API |
|---|---:|---:|---|
| `profile` | `mainstream` | `unrestricted` | Um dos dois perfis |
| `min_runtime_minutes` | 60 | 0 | Inteiro de 0 a 600 |
| `min_letterboxd_ratings` | 10000 | 0 | Inteiro de 0 a 1000000000 |
| `exclude_concerts` | `true` | `false` | Booleano |
| `exclude_extras` | `true` | `false` | Booleano |

Valores explícitos substituem os padrões de qualquer perfil. Zero desativa o respectivo corte numérico. `min_letterboxd_ratings` usa a contagem **global do snapshot Letterboxd**, nunca a quantidade de notas no treino. O perfil mainstream deixa 13.539 candidatos dentre os 133.231 filmes, antes da exclusão dos assistidos. O treinamento, os pesos e o histórico disponível para personalização são preservados: filmes curtos ou fora dos cortes continuam contribuindo ao perfil quando identificados e com suporte colaborativo.

Para receber candidatos sem esses filtros, acrescente `profile=unrestricted` ao envio dos mesmos arquivos:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/recommendations \
  -F 'ratings_file=@/caminho/ratings.csv' \
  -F 'watched_file=@/caminho/watched.csv' \
  -F 'limit=10' \
  -F 'profile=unrestricted'
```

Também é possível enviar, por exemplo, `-F 'profile=mainstream' -F 'min_runtime_minutes=90' -F 'min_letterboxd_ratings=20000' -F 'exclude_concerts=true' -F 'exclude_extras=true'`. Os filtros são aplicados ao catálogo **antes do top-k**, seguidos da exclusão dos assistidos; a ordenação usa o score bruto. Se faltarem candidatos, a resposta pode conter menos itens ou uma lista vazia com aviso, sem relaxar os filtros automaticamente.

Duração ou contagem global ausente/inválida exclui o candidato quando seu corte positivo estiver ativo. A exclusão de concertos usa evidência de distribuidoras e uma heurística conservadora de títulos de apresentações com gênero Music e sem gêneros narrativos; a proveniência registra o método. Music, Documentary e tópicos relacionados a concertos não são, por si, uma classificação de tipo. Filmes como Whiplash e documentários musicais são preservados. **Tipo desconhecido permanece elegível**, portanto a exclusão de concertos/extras é parcial. Extras de produção classificados por fontes específicas são removidos; não há regra geral contra documentários, ficção televisiva ou títulos que apenas contenham making-of. O catálogo registra as evidências das classificações.


## Formato dos arquivos

CSV separado por vírgulas, UTF-8 (com ou sem BOM), com cabeçalhos em qualquer ordem e colunas extras permitidas. O ZIP completo é aceito pela modalidade de exportação; planilhas Excel e CSV com ponto e vírgula não são aceitos. Títulos com vírgulas precisam estar entre aspas, conforme as regras de CSV.

Exemplo mínimo de **ratings.csv**:

```csv
Date,Name,Year,Letterboxd URI,Rating
2026-11-23,Toy Story,1995,https://boxd.it/example,4.5
```

`Name`, `Year` e `Rating` são obrigatórias no cabeçalho. `Date` e `Letterboxd URI` são opcionais e os links nunca são acessados. Notas devem ir de 0,5 a 5 em passos de 0,5, com ponto decimal no arquivo. Nota vazia significa filme sem avaliação, nunca zero. Ano vazio é aceito; exige um link canônico identificável para reconhecer o filme. Links no formato `https://letterboxd.com/film/slug/` são usados localmente como identificador estável, inclusive para nomes traduzidos. Se o ano informado conflitar com o identificador, a linha fica em `unmatched` com `metadata_conflict`. Links curtos `boxd.it` não são resolvidos pela rede; nesses casos, usa-se título normalizado e ano exato. Títulos ambíguos ficam em `unmatched`, sem escolher um filme arbitrariamente.

Em **watched.csv**, são obrigatórias apenas `Name` e `Year`; uma eventual coluna `Rating` é ignorada. Os dois arquivos são unidos por título (ignorando caixa/espaços repetidos) e ano. Duplicatas são consolidadas: a última nota não vazia prevalece, e um registro de assistido nunca apaga uma nota.

Cada arquivo pode ter até 10 MiB e 100.000 registros. Uma linha inválida rejeita a importação inteira com indicação do problema; não há importação parcial silenciosa.

## Resposta e limitações

A resposta preserva `recommendations`, `model_version`, `diagnostics` e `warnings` e adiciona `filters` no modelo Letterboxd. No modelo Letterboxd, cada recomendação inclui:

- `id`: string com o slug estável do filme no Letterboxd (substitui o ID numérico MovieLens no modelo padrão).
- `letterboxd_url`, título e ano.
- `score`: pontuação bruta usada para ordenar, inclusive quando sai da escala; `estimated_rating`: a mesma previsão limitada a 0,5–5. A estimativa ainda não é calibrada: um 5 exibido pode resultar apenas desse limite. Esses valores não são probabilidades de satisfação nem confiança.
- `fallback`: `false` para previsão personalizada pela fatoração; `true` para média suavizada de um filme sem suporte no treino. Não representa uma medida de confiança.

O perfil novo é calculado a partir das notas dos filmes identificados com pelo menos 20 avaliações no treino. O modelo combina média geral, tendência do filme, tendência do usuário e afinidade entre os 64 fatores. O catálogo contém filmes de 1965 em diante; títulos com suporte insuficiente permanecem disponíveis com fallback. Todos os assistidos identificados são excluídos, tenham nota ou não.

`filters` informa os valores efetivos do perfil, `candidate_total`, `candidate_eligible` e `candidate_excluded` antes dos assistidos; `candidate_watched` conta os elegíveis já vistos e `candidate_unseen` os elegíveis restantes. `excluded_by_reason` separa duração/contagem abaixo do corte, metadados ausentes e concertos identificados. Os motivos podem se sobrepor (`reason_counts_overlap=true`), portanto não devem ser somados como um total único. `concert_status_unknown` é informativo e não implica exclusão.

Diagnósticos:

- `watched_collected`: filmes únicos importados; `ratings_found`: avaliações importadas.
- `movies_matched`: filmes identificados, incluindo assistidos sem nota.
- `ratings_matched`: filmes avaliados identificados; `ratings_used`: avaliações efetivamente usadas na personalização.
- `ratings_without_support`: avaliações identificadas que ficaram fora do perfil por falta de suporte no treino.
- `match_ratio` e `personalization_ratio`: proporções entre 0 e 1, relativas às avaliações importadas.
- `raw_scores_outside_scale`: candidatos elegíveis e não vistos com score fora de 0,5–5; `estimated_ratings_clipped`: recomendações devolvidas cuja estimativa foi limitada, com aviso quando maior que zero.
- `unmatched`: filmes não identificados, ambíguos, sem metadados suficientes ou com conflito de ano/identificador. A exclusão de assistidos só pode ser garantida para filmes identificados.

É necessária pelo menos uma avaliação identificada com suporte no treino. Menos de cinco gera aviso de baixa evidência; proporção de personalização inferior a 50% gera aviso de baixa cobertura. Traduções sem identificador canônico e divergências de ano continuam sujeitas a falha de identificação; não se usa aproximação de ano que possa confundir remakes.

Históricos não são armazenados permanentemente nem registrados em logs pela aplicação. O framework pode usar arquivos temporários durante o upload; eles são fechados ao terminar a requisição. Apenas os artefatos compartilhados do modelo permanecem no disco. Não há login ou banco de usuários. A API continua destinada a execução local.

Erros: 413 `FILE_TOO_LARGE`, 422 `INVALID_CSV` ou `INSUFFICIENT_HISTORY`. Validação de campos do formulário usa o formato padrão FastAPI (`detail`). Os antigos erros de Cloudflare e coleta foram removidos. `GET /health` verifica o modelo carregado; `MODEL_DIR` configura o diretório de artefatos (padrão `artifacts/letterboxd-factorization-mainstream-v3`). O carregador também aceita o formato 1 legado, com IDs numéricos, quando explicitamente configurado.

## Testar

```bash
pytest -q
MOVIELENS_ZIP='/caminho/ml-100k.zip' pytest -q
```

Os testes que dependem de datasets, bibliotecas opcionais ou artefatos locais são pulados quando eles estão ausentes. Com `MOVIELENS_ZIP`, também roda a regressão legada RMSE 0,9410394212638097. Com o bundle Letterboxd exportado, o teste da API padrão usa a fatoração real. No ambiente `.venv-ml` desta máquina, a suíte passou com **152 testes**, incluindo a regressão MovieLens com `MOVIELENS_ZIP`, contratos da API, máscaras antes do top-k, pesos congelados e a equação de inferência. A equivalência com o experimento original é verificada usando seu bundle original e perfil unrestricted; a versão atual muda explicitamente a regularização do perfil novo.

O teste do endpoint via TestClient com os CSVs pessoais manteve 123 avaliações usadas de 135 importadas, em ambos os perfis. No padrão, 13539 candidatos elegíveis e 13408 não vistos; com `min_letterboxd_ratings=100000`, 3516 elegíveis e 3392 não vistos. Foram retornadas dez recomendações em cada caso e os assistidos identificados foram excluídos. Evidência: `reports/mainstream/api_profile_checks_v3.json`; sem histórico bruto salvo e sem servidor persistente.

### Validação da regularização de inferência

A regularização de inferência 1 foi escolhida no piloto v2 de 2.000 episódios. Ela foi mantida fixa após as correções externas de classificação v3 e comparada ao valor anterior nos 24.308 usuários restantes de validação, sem nova seleção. Na lista final idêntica de candidatos, NDCG@10 elegível: 0.0682098 → 0.0751370 (+10.16%); Recall@10 elegível: 0.0135270 → 0.0173932 (+28.58%); RMSE bruto: 0.867572 → 0.698921. Isso é uma reanálise condicional de validação, não um novo teste independente. O split de teste Letterboxd não foi reavaliado, os pesos não mudaram e as métricas antigas correspondem ao experimento histórico.

A regularização melhorou o ranking, mas **as estimativas ainda não estão calibradas**: 67.90% do top 10 da confirmação tem score bruto ≥5. No seu CSV, 7 de dez estimativas foram limitadas; no corte de 100 mil avaliações, 4. O filtro preserva documentários musicais e ficção; tipos desconhecidos ainda podem passar. Vale priorizar metadados de tipo e calibração da nota exibida antes de retreinar. Evidências finais: `reports/mainstream/foldin_confirmation_v3.json` e `.md`, seleção original `foldin_pilot_v2.json`, `bundle_build_v3.json` e `api_profile_checks_v3.json`. Os resultados v1/v2 foram preservados como históricos.


Para um recorte mais popular, acrescente `-F 'min_letterboxd_ratings=100000'` à requisição. Esse parâmetro muda apenas os candidatos de saída. Para explorar o catálogo sem esses filtros, use `-F 'profile=unrestricted'`; isso não desfaz o ajuste de regularização do modelo atual.

## Histórico dos estudos de dados (antes da integração)

As seções abaixo registram as etapas anteriores e suas decisões no momento do experimento. O estado atual da API é o descrito no início deste documento: fatoração Letterboxd integrada.

O MovieLens 32M foi baixado para `.data/ml-32m.zip` e seu MD5 verificado com a fonte oficial (`d472be332d4daa821edc399621853b57`). A extensão oficial MovieLens Beliefs release 2 está em `.data/ml_belief_2024_data_release_2.zip`. Dados brutos são ignorados pelo Git.

```bash
.venv/bin/python scripts/analyze_movielens.py
.venv/bin/python scripts/analyze_beliefs.py
```

Os relatórios agregados estão em `reports/movielens32m/analysis.json` e `reports/movielens32m/beliefs_analysis.json`. O primeiro calcula retenção por suporte/ano e audita disponibilidade de candidatos em 2023, aplicando filtros determinados apenas no treino anterior a 2023. Isso não mede acurácia, Recall ou NDCG e não substitui um experimento de modelos.

O estudo Beliefs conta apenas notas válidas entre 0,5 e 5; registra e exclui valores -1 e ausentes. Não usa expectativas nem notas preditas. Os dados das duas fontes ainda não foram mesclados, e não foi presumida compatibilidade entre identificadores de usuários. O backend continua usando o artefato MovieLens 100K existente.

## Preparação compacta do MovieLens (reserva)

Instale `pip install -e '.[test,data]'` e execute `recomendai-dataset`. O comando usa `.data/ml-32m.zip` e grava um diretório novo em `.data/processed/ml32m-1965-min20/`; não sobrescreve saídas existentes.

Política escolhida: filmes com ano conhecido de 1965 em diante e pelo menos 20 notas entram no componente colaborativo. Filmes abaixo de 20 notas continuam em `catalog.parquet`, com status `rare`. Filmes sem ano permanecem apenas no catálogo para revisão; os anteriores a 1965 são removidos desse recorte. O mínimo de notas não implica um mínimo novo por usuário.

Saídas: catálogo com IDs TMDB/IMDb e coluna da matriz, mapeamento de usuários, avaliações Parquet/ZSTD e matriz CSR comprimida. As notas são codificadas sem perda como inteiros `rating_x2` (0,5 vira 1; 5 vira 10). **Converta para float32 e divida por 2 antes de calcular estatísticas ou treinar; não faça aritmética do modelo em uint8.** A matriz CSR guarda apenas entradas observadas e não cria uma matriz densa usuário × filme ou filme × filme.

Para uma preparação exclusiva de treino temporal, use `recomendai-dataset --train-before 2023-01-01 --output .data/processed/ml32m-train-before-2023`. Nesse caso, o suporte é calculado apenas com as notas anteriores ao corte. A preparação sem corte ainda não constitui um conjunto de treino/teste para medir acurácia.

A execução real resultou em 20.943 filmes colaborativos, 30.031.614 notas e 200.942 usuários ativos. O catálogo tem 75.099 títulos, incluindo 53.539 raros e 617 sem ano. A matriz usa 150.961.842 bytes (~144 MiB) em memória. Resumo validado: `reports/movielens32m/prepared_summary.json`.

Esses arquivos são dados preparados, **não um modelo treinado**. O endpoint continua usando o artefato 100K original até a implementação e validação do próximo recomendador. Filmes raros preservados no novo catálogo ainda precisarão do componente por conteúdo para receber recomendações personalizadas.

O arquivo de filmes publicado pelo dataset Letterboxd 2026 foi inspecionado separadamente; auditoria em `reports/letterboxd2026/metadata_audit.json`. A tabela de notas desse dataset ainda não foi baixada nem validada. Isso não reintroduz scraping de perfis: são arquivos já publicados por terceiros.

## Fonte principal escolhida para o próximo modelo

Decisão: usar `titouann/letterboxd-140M-movies-ratings-2026` como fonte principal. MovieLens 32M/Beliefs ficam de reserva, sem mesclar usuários ou notas entre fontes nesta etapa. O comando `recomendai-dataset` acima ainda prepara especificamente o MovieLens de reserva; não muda o modelo da API.

Versão fixada: `e4f689e73dbf6fc51cbe21672a1806f676376900`. Arquivos publicados são baixados em `.data/letterboxd2026/` e verificados contra SHA-256 informado pelo repositório:

```bash
.venv/bin/python scripts/fetch_letterboxd.py
.venv/bin/python scripts/audit_letterboxd.py
```

A auditoria percorre todas as notas em blocos, verifica escala, nulos, pares usuário/filme, existência dos filmes, suporte e correspondência com as contagens dos metadados. O relatório é gravado em `reports/letterboxd2026/ratings_audit.json`.

Política mantida para o próximo treinamento: ano conhecido de 1965 em diante; mínimo de 20 notas por filme; representação esparsa/compacta; catálogo separado dos itens elegíveis ao componente colaborativo. A fonte já excluiu filmes com menos de 20 notas, então esses raros não podem ser recuperados deste arquivo e precisarão de catálogo complementar.

O usuário aceitou as limitações de notas sem data, predominância do diário e amostra selecionada. A fonte representa avaliações de contas da comunidade, não uma tabela de crítica especializada, mas não comprova identidade humana nem informa profissão. Não há como assegurar que todas as contas sejam de amadores ou excluir críticos com esses campos. Não é feita tentativa de reidentificação.

A licença declarada pelo autor é CC BY-NC 4.0 para a compilação; sua documentação reconhece limites sobre direitos de terceiros. A escolha da fonte não implica validação jurídica da coleta original. Card: https://huggingface.co/datasets/titouann/letterboxd-140M-movies-ratings-2026 .

Esta decisão e a auditoria de dados não constituem treinamento nem troca do artefato servido. A API segue usando o modelo 100K original até implementar e avaliar o próximo recomendador.

### Resultado da auditoria integral da fonte principal

Os dois arquivos publicados foram baixados e seus SHA-256 conferidos na revisão fixada. A auditoria percorreu 141.455.748 notas de 263.100 usuários e 157.381 filmes: sem valores nulos, notas válidas em passos de meia estrela, pares usuário/filme únicos e contagens por filme idênticas aos metadados. O suporte mínimo observado foi de 60 notas por usuário e 20 por filme.

Aplicando ano conhecido de 1965 em diante e mínimo de 20 notas: 133.231 filmes e 131.314.023 avaliações. Os 52 filmes sem ano ficam destinados apenas ao catálogo para revisão. Não há itens abaixo de 20 avaliações nesta fonte, pois foram removidos pelo publicador.

Relatório verificado: `reports/letterboxd2026/ratings_audit.json`. Isso valida a integridade estrutural, não identidade/profissão dos usuários, representatividade da população ou qualidade de um modelo ainda não treinado. Preparar o treino/validação e substituir o artefato da API continuam pendentes.

## Experimento offline: três referências

A API não é migrada por este experimento. Os módulos `ml_data`, `ml_models`, `ml_eval` e `experiment` trabalham em diretório separado, ignorado pelo Git. Os artefatos pickle/checkpoints são locais e confiáveis; não carregue modelos recebidos de terceiros.

```bash
python3 -m venv --system-site-packages .venv-ml
.venv-ml/bin/pip install -e '.[test,data,ml]'
.venv-ml/bin/python -m recomendai.experiment prepare
.venv-ml/bin/python -m recomendai.experiment run
```

Para Radeon, instale primeiro o PyTorch ROCm no ambiente isolado conforme a documentação oficial AMD. Nesta máquina foi usado o índice `https://stable.repo.amd.com/rocm/whl-next/` com `torch[device-gfx1102]`, sem modificar drivers. A versão instalada e o teste funcional ficam nos relatórios; uma instalação CUDA não usa esta GPU.

A semente 42 divide usuários em 80/10/10 (210.480/26.310/26.310), sem sobreposição. Validação e teste usam 80% do histórico como contexto e 20% oculto, exigindo cinco notas de cada lado. Não há divisão temporal porque a fonte não tem timestamps. Os filmes são os de 1965 em diante; títulos sem ano ficam em catálogo de revisão. O mínimo de 20 notas é recalculado exclusivamente no treino e novamente no piloto de 5% dos usuários de treino.

Referências: média suavizada (20/100), item-item regularizado com shrinkage 25, suporte comum ≥3 e 100/200 vizinhos globais (até 50 do contexto), fatoração com 64/128 fatores e L2 0,0001/0,001. Fatoração usa Adam 0,001, lotes iniciais de 65.536, até 20 épocas e parada antecipada com paciência três. O melhor estado e o otimizador são preservados em checkpoint; vizinhos são salvos em blocos retomáveis. Ausência de nota não é zero e itens sem suporte usam o mesmo fallback de média suavizada entre modelos.

O comando `run` começa pelo benchmark, mede GPU/CPU, blocos de similaridade e scoring de catálogo completo. O supervisor limita RSS a 20 GiB, o allocator GPU a 75% da VRAM, cada configuração a quatro horas e o experimento a 12 horas, além da preparação. As estimativas aplicam margens conservadoras. O custo de avaliação item-item usa um grafo replicado dos blocos amostrados apenas para medir tempo; esses resultados não são acurácia de um modelo treinado. Se o orçamento não passar, `gate.json` explica o bloqueio e o treino completo não começa. Não altere cortes de filmes, teste ou quantidade de dados silenciosamente para fazer caber.

Se o benchmark aprovar, o mesmo comando seleciona configurações no piloto, treina uma finalista por referência e seleciona por NDCG@10 na validação completa (diferenças abaixo de 1% relativo favorecem latência e tamanho do artefato). A seleção é congelada antes do teste. Cada finalista é avaliada no teste sem escolher novamente o vencedor. Arquivos de teste existentes impedem nova avaliação automática no mesmo diretório; checkpoints não autorizam retuning pelo teste.

Relatórios em `experiments/letterboxd-v1/reports/`: benchmarks por algoritmo/dispositivo, `gate.json`, validações, seleção e teste. São incluídos Recall@10, RMSE e cobertura, diversidade de gêneros, faixas de histórico, filmes raros e lançamentos desde 2024, e intervalos bootstrap por usuário. Relevância significa nota oculta ≥4; não são amostrados negativos. Métricas de benchmark de modelos parcialmente treinados servem apenas para medir custo.

Depois de uma seleção bem-sucedida, testar CSV offline:

```bash
.venv-ml/bin/python -m recomendai.experiment csv --ratings /caminho/ratings.csv --watched /caminho/watched.csv
```

Omita `--watched` se necessário. O adaptador usa correspondência conservadora de título/ano, exclui todos os assistidos identificados e não persiste o CSV. A integração desse modelo ao endpoint é uma etapa separada.

### Benchmark medido nesta máquina

Os testes funcionais passaram na RX 7600 com PyTorch `2.15.0+rocm10.2.0`. A suíte final passou com **50 testes**. O ambiente foi registrado em `reports/experiments/environment.json`.

Com 105.340.933 notas no treino, mediu-se aproximadamente 513 mil/258 mil notas por segundo na CPU para 64/128 fatores e 5,37 milhões/2,83 milhões na GPU. A projeção para 20 épocas, com margem de 1,5, é de 103/204 minutos em CPU e 10/19 minutos em GPU. Isso não é um treinamento completo nem uma afirmação de qualidade. Validações intermediárias, finais e teste elevam a projeção GPU para aproximadamente 50/99 minutos por configuração.

O item-item exato teve projeção de **29,6 horas apenas para construir o grafo**. Sua estimativa de scoring usa um grafo replicado dos blocos amostrados somente para medir custo; não representa acurácia de um grafo completo. O supervisor barrou os treinos completos por exceder quatro horas por configuração e 12 horas no total. Não houve consumo da partição de teste nem troca do modelo da API.

Relatórios agregados persistidos: `reports/experiments/benchmark_summary.json` e `reports/experiments/timing_comparison.json`; logs detalhados em `experiments/letterboxd-v1/reports/`. A preparação preservou também os 52 títulos sem ano em catálogo separado de revisão.

Antes de retomar, revisar a referência item-item: medir uma implementação otimizada/aproximada ou autorizar um recorte de treino específico para essa referência, registrando a diferença experimental. Não reduzir o conjunto de teste nem alterar os filtros automaticamente. Fatoração e popularidade cabem no orçamento medido, mas nenhuma configuração completa foi iniciada enquanto o gate conjunto está reprovado.


### Item-item com 20% dos usuários de treino

Revisão autorizada: o item-item usa uma amostra determinística de 20% dos usuários **da partição de treino**, mantendo seus históricos completos. Popularidade e fatoração continuam com 100% dessa partição. Validação e teste são os mesmos, com os mesmos contextos e notas ocultas. Portanto, a comparação mede alternativas com volumes diferentes de treinamento; não isola apenas o efeito do algoritmo.

```bash
.venv-ml/bin/python -m recomendai.experiment run --root experiments/letterboxd-v2-item20 --data experiments/letterboxd-v1/data --item-fraction 0.2
```

A base original e os relatórios v1 são preservados. A versão v2 referencia a preparação existente, salva os IDs sorteados em `item_train_users.npy`, e registra semente, hashes da amostra/divisão e volumes em `item_cohort.json` e em cada validação. Pilotos usam 5% da respectiva amostra de treino. O mínimo de 20 notas é recalculado em cada treino; filmes sem suporte continuam no catálogo com fallback.

O item-item compacta as matrizes intermediárias para apenas os filmes com suporte, calcula blocos somente desses alvos e mantém os IDs originais no grafo esparso final. Seleção de colunas usa CSC; pontuação usa operações esparsas vetorizadas, preservando o limite de 50 vizinhos do contexto. Checkpoints registram o mapeamento dos itens. O novo benchmark deve passar pelo mesmo orçamento antes de liberar qualquer treino completo.


O novo benchmark aprovou o orçamento: item-item projeta 9,6 minutos de construção e 15,3 minutos por avaliação completa; fatoração GPU projeta 9,8/18,9 minutos para 20 épocas com 64/128 fatores, mais avaliações. A projeção conservadora conjunta foi de 3h46, abaixo de 12h. São estimativas de custo; a qualidade será registrada após o treino. Resumo: `reports/experiments/item20_benchmark.json`.


### Resultado da comparação offline

A execução foi concluída em aproximadamente 64,5 minutos, incluindo pilotos, treinos, validações, testes e uma interrupção do supervisor. A fatoração com 64 fatores e L2 0,0001 foi selecionada na validação: NDCG@10 de 0,046505, contra 0,016476 do item-item e 0,010152 da popularidade. O teste reservado confirmou o resultado: 0,046649 / 0,016374 / 0,010109, respectivamente, em 26.306 usuários. A seleção foi congelada antes de abrir o teste e permaneceu intacta na recuperação.

O item-item final usou 42.096 usuários, 21.124.258 notas, 49.365 filmes com suporte e 200 vizinhos; construção em 5,46 minutos e artefato de 81,2 MiB. A fatoração usou a partição completa de 210.480 usuários, 105.340.933 notas e 118.961 filmes com suporte; terminou após seis épocas, preservando a terceira, com 6,20 minutos de ajuste incluindo validações intermediárias e artefato de 37,7 MiB. A comparação registra volumes de treinamento diferentes; não mede isoladamente o efeito de reduzir dados. A fonte completa continua preservada.

O item-item teve maior cobertura do catálogo e diversidade; a fatoração venceu NDCG@10 e Recall@10 nas três faixas de histórico avaliadas. Ver `reports/experiments/item20_comparison.md` e o JSON associado para métricas, intervalos pareados, estratos e volumes. As verificações confirmaram usuários separados entre treino, validação e teste. A suíte passou com **55 testes**.

A API segue com o modelo MovieLens 100K. Integrar a fatoração selecionada e validar o CSV real é uma próxima etapa separada.

O comando `run` recusa reiniciar o treino quando `selection.json` já existe. Para recuperar somente testes faltantes após interrupção, preservando a seleção:

```bash
.venv-ml/bin/python scripts/resume_frozen_tests.py --root experiments/letterboxd-v2-item20
```

Se houver um worker de teste ainda ativo, use também `--adopt-pid PID`. A recuperação aguarda esse processo, preserva relatórios existentes e confere os hashes dos artefatos. Nesta execução, a popularidade e o item-item não foram avaliados novamente. O tempo total recuperado é aproximado e o pico de RAM anterior à adoção do worker item-item não está disponível; os detalhes estão em `reports/recovery.json` da execução.

Para reconstruir apenas o relatório, sem treino ou inferência:

```bash
.venv-ml/bin/python scripts/summarize_experiment.py --root experiments/letterboxd-v2-item20 --output reports/experiments/item20_comparison
```


## Integração da fatoração à API — 23/11/2026

O modelo selecionado foi exportado e conectado ao endpoint existente. O teste HTTP real de `POST /api/v1/recommendations` enviou um CSV de exemplo com cinco filmes modernos avaliados e um assistido sem nota: resposta 200, dez recomendações, todas as cinco notas usadas e seis filmes identificados excluídos. Foi executado no ambiente `.venv`, sem PyTorch instalado. Esse exemplo não é o CSV pessoal do usuário.

Evidência: `reports/api/factorization_integration.json`. O caso real de títulos ambíguos `Arrival` (2016) está coberto por teste: título/ano sozinho é recusado como ambíguo; o link canônico identifica o filme correto. A normalização preserva outros alfabetos, evitando que títulos japoneses diferentes sejam reduzidos à mesma chave vazia.

A integração pode ser verificada em http://127.0.0.1:8000/health e utilizada em http://127.0.0.1:8000/docs. O formato de upload continua sendo multipart com `ratings_file`, `watched_file` opcional e `limit`.


## Fechamento do perfil mainstream v3 — 24/11/2026

Padrão ativado no código e no bundle validado; 152 testes passaram. A revisão final foi feita com escopo limitado, sem retreinar nem iniciar o backend. O catálogo completo e os bundles anteriores foram preservados.

Para iniciar e parar:

```bash
cd /home/mariolol/projetos/recomendAI
.venv/bin/python -m uvicorn recomendai.api:app --host 127.0.0.1 --port 8000 --workers 1
```

Encerre com **Ctrl+C**. Se houver uma instância antiga aberta, reinicie-a para carregar o bundle v3. O upload continua em `/api/v1/recommendations`.


## Frontend Angular — ZIP, CSVs e detalhes dos filmes

O frontend fica em `frontend/`, usa Angular 22 e requer Node 24.15 ou superior na série 24. O Node instalado nesta máquina é compatível. O backend aceita o ZIP completo em `letterboxd_zip` **ou** `ratings_file` e `watched_file` opcional no endpoint existente; não misture as modalidades. Os demais parâmetros permanecem iguais. Limites: ZIP 50 MiB, até 10.000 entradas / 200 MiB descompactados declarados, CSVs 10 MiB cada. Apenas os CSVs necessários são lidos, sem extração para caminhos do ZIP.

Preparação em outra máquina:

```bash
.venv/bin/pip install -e '.[test]'
npm --prefix frontend ci
.venv-ml/bin/python scripts/build_movie_index.py
```

O índice requer o Parquet original e pyarrow no ambiente de dados; é independente dos pesos do modelo. Sem índice, os detalhes usam apenas os campos existentes no bundle. Configure o token **no terminal do backend**, sem colocá-lo no Angular ou em arquivos versionados:

```bash
read -rs -p 'Token de leitura TMDB: ' TMDB_READ_ACCESS_TOKEN
export TMDB_READ_ACCESS_TOKEN
.venv/bin/python -m uvicorn recomendai.api:app --host 127.0.0.1 --port 8000 --workers 1
```

Use o API Read Access Token da conta TMDB. `.env.example` documenta as variáveis; arquivos `.env` não são carregados automaticamente. O token só sai do backend para autenticação no TMDB; o histórico importado não é enviado ao TMDB. Metadados de filmes consultados ficam no cache SQLite por sete dias, sem histórico de usuário.

Em outro terminal:

```bash
cd /home/mariolol/projetos/recomendAI
npm --prefix frontend start
```

Abra **http://127.0.0.1:4200**. Encerre cada serviço com **Ctrl+C** no respectivo terminal. Reinicie uma API antiga antes de testar: versões anteriores não aceitam ZIP nem oferecem detalhes.

`GET /api/v1/movies/{slug}` retorna metadados locais e enriquecimento TMDB opcional, incluindo `metadata_status` (`local`, `tmdb`, `cached` ou `unavailable`). Slugs fora do catálogo retornam 404. Sem token ou em falha externa, a recomendação continua disponível com placeholder e metadados locais. Notas públicas são identificadas pela fonte e escala; a estimativa experimental do modelo fica nas informações técnicas.

```bash
npm --prefix frontend test -- --watch=false
npm --prefix frontend run build
.venv-ml/bin/python -m pytest -q
```

O build fica em `frontend/dist/frontend/browser`. A execução local usa o proxy Angular; não há implantação pública ou SSR. A organização separa o contrato da API e a identificação da fonte de importação; Refract e scraping ainda não estão implementados. A interface inclui atribuição TMDB, tema escuro, filtros, diagnóstico e detalhes acessíveis em diálogo nativo.
