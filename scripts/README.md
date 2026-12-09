# Dados e experimentos

Execute os comandos a partir da raiz do repositório. Use um ambiente Python 3.12 com as dependências opcionais de dados e ML:

```bash
python -m pip install -e '.[data,ml]'
```

## Comparar os modelos

O download usa uma revisão fixada do dataset Letterboxd e confere os hashes. O experimento prepara as partições por usuário, mede o custo dos modelos e executa o treino se os limites de tempo e memória forem atendidos. Use um diretório novo para cada comparação.

```bash
python scripts/fetch_letterboxd.py
recomendai-experiment run --root experiments/letterboxd-novo --item-fraction 0.2
```

Após a conclusão, gere uma cópia da comparação dentro do diretório do experimento:

```bash
python scripts/summarize_experiment.py --root experiments/letterboxd-novo \
  --output experiments/letterboxd-novo/reports/comparacao
```

Se a avaliação for interrompida após congelar a seleção, use `python scripts/resume_frozen_tests.py --root experiments/letterboxd-novo` para retomar os testes faltantes com os mesmos modelos.

## Gerar e validar artefatos

Se a fatoração foi selecionada, exporte os pesos e o catálogo para o formato da API:

```bash
recomendai-export-factorization --root experiments/letterboxd-novo \
  --output artifacts/letterboxd-novo
```

`python scripts/evaluate_foldin.py --help` lista as opções do estudo de regularização de inferência. `python -m recomendai.ml.build_mainstream --help` mostra os insumos e relatórios exigidos para construir um bundle com a política Mainstream. A reconstrução do bundle histórico exige o código correspondente aos hashes registrados no estudo. [Histórico técnico](../docs/historico-tecnico.md)

## Operações auxiliares

- `python scripts/audit_letterboxd.py` confere a integridade da fonte de treino e gera o relatório da auditoria.
- `recomendai-dataset --help` descreve a preparação independente do MovieLens 32M. As análises exploratórias de MovieLens e Beliefs estão na [tag histórica](https://github.com/mariosuhr/recomendAI/tree/archive-angular/scripts).
- A geração do índice de metadados para uso local está no [README](../README.md#modelo-treinado-em-execução-local). O empacotamento do backend está no [guia de deploy](../docs/vercel.md).
