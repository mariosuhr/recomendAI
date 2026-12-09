# Histórico técnico do RecomendAI

A primeira versão do RecomendAI usava uma interface Angular para enviar exportações do Letterboxd. A versão atual usa uma extensão Chrome com o mesmo fluxo de inferência na API FastAPI. O carregamento da API usa bundles de fatoração em NPZ e JSON.

## Experimentos e artefatos

- A comparação offline documenta as partições por usuário, as alternativas de popularidade e item-item e a seleção da fatoração com 64 fatores. [Comparação dos modelos](../reports/experiments/item20_comparison.md)
- O piloto v2 selecionou a regularização do perfil de novos usuários. A confirmação v3 aplicou a política de candidatos revisada a uma parte separada da validação, preservando os pesos. [Piloto v2](../reports/mainstream/foldin_pilot_v2.md) · [Confirmação v3](../reports/mainstream/foldin_confirmation_v3.md)
- O relatório de geração do bundle registra a versão e os hashes dos pesos e do catálogo. Os dados brutos, experimentos e pesos reais ficam fora do Git. A remontagem a partir da revisão atual ainda exige resolver a divergência entre os hashes históricos de código e os arquivos atuais. [Registro do bundle v3](../reports/mainstream/bundle_build_v3.json)
- A política Mainstream atual limita a repetição de franquias no início do ranking. A inferência usa as avaliações identificadas com suporte no treino, inclusive quando esses filmes não são elegíveis como candidatos. Os testes de API cobrem paginação, filtros, exclusão de assistidos e essa política. [Testes do Mainstream](../tests/test_mainstream_api.py)

## Arquivo histórico

A tag [`archive-angular`](https://github.com/mariosuhr/recomendAI/tree/archive-angular) preserva a interface Angular, a regressão original do MovieLens 100K, os estudos alternativos de MovieLens 32M e Beliefs, o primeiro piloto de inferência e os registros de integração e deploy da aplicação web. [Histórico e comandos da época](https://github.com/mariosuhr/recomendAI/blob/archive-angular/docs/historico-tecnico.md)

Para os comandos atuais, consulte o [README](../README.md), o [mapa do backend](estrutura.md) e o [guia de deploy](vercel.md).
