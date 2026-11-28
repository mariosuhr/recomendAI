# Comparação offline: item-item reduzido e fatoração completa

O item-item recebeu 20% dos usuários da partição de treino, com históricos inteiros. Popularidade e fatoração receberam a partição completa. A base original foi preservada. A diferença de qualidade combina algoritmo e volume de dados; este experimento não mede isoladamente a perda causada pelo recorte.

Seleção congelada pela validação: **factorization**. Tempo total decorrido aproximado: 64.5 minutos. A API mantém o modelo anterior.

## Mesma validação para as três referências

| Referência | Usuários de treino | Notas no treino | Filmes com suporte | NDCG@10 | Recall@10 | Treino (min) | Avaliação (min) | Artefato (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Popularidade | 210,480 | 105,340,933 | 118,961 | 0.010152 | 0.004036 | 0.02 | 0.68 | 4.2 |
| Item-item (20% dos usuários de treino) | 42,096 | 21,124,258 | 49,365 | 0.016476 | 0.003158 | 5.46 | 7.19 | 81.2 |
| Fatoração (treino completo) | 210,480 | 105,340,933 | 118,961 | 0.046505 | 0.008823 | 6.20 | 7.30 | 37.7 |

Os volumes de notas acima incluem todas as observações disponíveis para estatísticas do treino. A fatoração ajusta embeddings apenas nos filmes com suporte; filmes raros continuam na avaliação com fallback. O catálogo comum contém 133.231 filmes de 1965 em diante.

A coluna Treino inclui as validações intermediárias da fatoração; Avaliação corresponde à validação completa.

Configurações selecionadas nos pilotos:

- Popularidade: `{"alpha": 100}`.
- Item-item (20% dos usuários de treino): `{"k": 200}`.
- Fatoração (treino completo): `{"factors": 64, "reg": 0.0001}`.

Intervalos pareados de 95% para a diferença de NDCG@10 na validação (500 reamostragens dos mesmos usuários):

- popularity_minus_item: -0.006324, IC [-0.007075, -0.005695].
- popularity_minus_factorization: -0.036353, IC [-0.037724, -0.034924].
- item_minus_factorization: -0.030029, IC [-0.031206, -0.028766].

## Validação por tamanho do histórico de contexto

| Notas no contexto | Usuários | Popularidade: NDCG@10 | Item-item: NDCG@10 | Fatoração: NDCG@10 |
|---|---:|---:|---:|---:|
| 5–49 | 428 | 0.004997 | 0.000586 | 0.007134 |
| 50–199 | 11387 | 0.005369 | 0.003710 | 0.011709 |
| 200 ou mais | 14493 | 0.014058 | 0.026963 | 0.074974 |

A fatoração completou 6 épocas; o melhor estado foi o da época 3, escolhido na validação intermediária.

## Teste após congelar a seleção

O teste não foi usado para retreinar ou selecionar novamente.

| Referência | Usuários avaliados | NDCG@10 | Recall@10 | RMSE | Cobertura do catálogo |
|---|---:|---:|---:|---:|---:|
| Popularidade | 26,306 | 0.010109 | 0.004023 | 0.8063 | 0.02% |
| Item-item (20% dos usuários de treino) | 26,306 | 0.016374 | 0.003239 | 0.7714 | 11.76% |
| Fatoração (treino completo) | 26,306 | 0.046649 | 0.008725 | 0.7566 | 6.89% |

Diagnósticos por tamanho de histórico, raros, lançamentos, diversidade, latência e intervalos individuais estão no JSON associado e nos relatórios detalhados do experimento.

Após uma interrupção do supervisor, o teste item-item existente foi aguardado e somente o teste faltante da fatoração foi iniciado. A seleção e os artefatos foram conferidos por SHA-256. O tempo total é aproximado a partir do timestamp da preparação, incluindo a interrupção; o pico de RAM anterior à adoção do teste item-item ficou desconhecido. Detalhes em `experiments/letterboxd-v2-item20/reports/recovery.json`.
