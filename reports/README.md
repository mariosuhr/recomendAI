# Relatórios

Registros das auditorias, benchmarks e validações. São evidências de execuções anteriores, não o estado atual da aplicação. Os resultados antigos são mantidos para comparação e reprodução; não devem ser sobrescritos para refletir mudanças posteriores.

| Pasta | Conteúdo |
| --- | --- |
| `letterboxd2026/` | Auditoria da fonte principal de dados. |
| `movielens32m/` | Análises das fontes alternativas MovieLens e Beliefs. |
| `experiments/` | Ambiente, benchmarks e comparação dos modelos. |
| `mainstream/` | Evolução dos filtros, regularização de inferência e validação dos bundles. |
| `api/` | Verificação da integração inicial da fatoração com a API. |
| `deployment/` | Validação HTTP pública da versão hospedada na Vercel, com métricas agregadas e sem histórico bruto. |
| `frontend/` | Smoke HTTP da integração inicial do Angular; não substitui a suíte atual nem comprova revisão visual. |

A comparação dos modelos está em [experiments/item20_comparison.md](experiments/item20_comparison.md). A confirmação da política mainstream v3 está em [mainstream/foldin_confirmation_v3.md](mainstream/foldin_confirmation_v3.md). Arquivos binários de máscaras fazem parte da reprodução dos estudos; não são resíduos de build.
