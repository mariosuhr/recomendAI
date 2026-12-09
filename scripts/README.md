# Scripts de dados, experimentos e deploy

Execute os comandos a partir da raiz do repositório.

| Script | Finalidade |
| --- | --- |
| `prepare_vercel.py` | Empacota a API e o bundle de produção em `.deploy/vercel/`. |
| `build_movie_index.py` | Gera o índice de metadados a partir do Parquet local. |
| `fetch_letterboxd.py` | Baixa a revisão fixada do dataset no Hugging Face e confere os hashes. |
| `audit_letterboxd.py` | Audita os arquivos da revisão usada no estudo Letterboxd. |
| `evaluate_foldin.py` | Avalia a regularização de inferência com os pesos congelados. |
| `resume_frozen_tests.py` | Retoma avaliações faltantes com a seleção já congelada. |
| `summarize_experiment.py` | Consolida os resultados da comparação de modelos. |

O [mapa do backend](../docs/estrutura.md) lista os comandos instalados. As análises exploratórias de MovieLens e Beliefs estão na [tag histórica](https://github.com/mariosuhr/recomendAI/tree/archive-angular/scripts).
