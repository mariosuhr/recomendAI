# Scripts de dados e experimentos

Execute os scripts a partir da raiz do projeto. Eles não participam do atendimento das requisições da API.

| Script | Finalidade |
| --- | --- |
| `prepare_vercel.py` | Gerar o pacote de produção com frontend, inferência e modelo comprimido; saída local em `.deploy/vercel/`. |
| `build_movie_index.py` | Gerar o índice de metadados usado na interface a partir do Parquet local. |
| `fetch_letterboxd.py` | Baixar a revisão fixada do dataset no Hugging Face e conferir hashes; não faz scraping de perfis. |
| `audit_letterboxd.py` | Auditar os arquivos do dataset Letterboxd. |
| `analyze_movielens.py` | Analisar e preparar a fonte alternativa MovieLens. |
| `analyze_beliefs.py` | Analisar a fonte alternativa Beliefs. |
| `evaluate_foldin.py` | Avaliar a regularização de inferência sem retreinar os pesos. |
| `resume_frozen_tests.py` | Retomar avaliações faltantes preservando a seleção do experimento. |
| `summarize_experiment.py` | Consolidar os resultados das referências comparadas. |

Os scripts de dados exigem as dependências opcionais correspondentes. Consulte o [histórico técnico](../docs/historico-tecnico.md) antes de repetir experimentos; preserve os artefatos e as partições de avaliação existentes.
