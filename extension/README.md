# RecomendAI para Letterboxd

A versão 0.5 abre RecomendAI como uma seção dentro do Letterboxd: preserva o cabeçalho e a navegação, substitui a área abaixo e usa a estrutura da Watchlist, com pôsteres à esquerda e funções/filtros à direita. O link fica imediatamente após Network, usando suas classes nativas. Não há bandeja nem nova aba do navegador ao clicar nesse link.

## Instalar e atualizar

Baixe o [ZIP da versão 0.5.12](https://github.com/mariosuhr/recomendAI/releases/tag/v0.5.12) e extraia em uma pasta. Em `chrome://extensions`, ative **Modo do desenvolvedor**, escolha **Carregar sem compactação** e selecione a pasta que contém `manifest.json`.

Para compilar do código-fonte, use Node.js 24 e npm:

```bash
npm --prefix extension ci
npm --prefix extension run build
```

Selecione `extension/dist` ao carregar o build local no Chrome.

Se já instalou, clique em Recarregar no cartão da extensão e atualize a página do Letterboxd. Feche as abas antigas do painel para usar a versão atual. Recarregar perde os checkpoints temporários; conclua ou cancele uma coleta antes de atualizar.

## Usar

1. Abra um perfil e clique em RecomendAI, ao lado de Network. A área de conteúdo muda dentro da mesma página para as recomendações. Voltar e Avançar do navegador restauram ou reabrem a seção. O ícone na barra do Chrome continua disponível como alternativa.
2. Na coluna direita, informe o usuário e clique em **Iniciar coleta de dados**. As páginas avançam automaticamente em uma aba dedicada, e você pode acompanhar o progresso no painel.
3. O progresso aparece após iniciar. Quando a coleta estiver completa, o bloco de importação fica recolhido e os filtros são liberados.
4. Selecione os gêneros com cliques e ajuste as opções avançadas desejadas. Nenhum selecionado inclui todos; vários usam a regra de qualquer um dos selecionados.
5. Clique em Gerar recomendações. Passe o mouse sobre um pôster ou use Tab para acessar os dois ícones. O ícone de informação abre os detalhes do filme. O ícone de link externo abre a página do filme no Letterboxd.

O histórico só é enviado à API por sua ação de gerar. Consultar gêneros e detalhes não envia o histórico. Uma falha da API preserva a coleta para repetir o envio. Coletas em andamento ficam na sessão. Cada coleta concluída é salva por perfil no armazenamento local da extensão, com data e o registro mais recente que puder ser lido no Diário público. O comando de apagar dados remove a coleta daquele perfil. Erros descartam filmes parciais e preservam a última coleta completa.

Se aparecer Cloudflare, confirme manualmente uma vez. Se repetir, encerre a tentativa; não repita cliques. A extensão também detecta desafios repetidos e não usa histórico incompleto para recomendar.

## API local e produção

O build padrão usa somente `https://recomendai-ashen.vercel.app`. Não precisa iniciar o site ou a API local.

```bash
npm --prefix extension run build:local
.venv/bin/python -m uvicorn recomendai.api:app --host 127.0.0.1 --port 8000
```

Para testar o backend local, carregue `extension/dist-local`. Essa variante permite somente `http://127.0.0.1:8000`. Cada instalação tem sessão própria; evite manter variantes duplicadas ativas durante o teste.

O cliente envia `ratings.csv` e `watched.csv` gerados em memória ao endpoint existente. O envio tem limite de 4 MB e prazo de 20 segundos. A API de produção preserva filmes com o mesmo título e ano quando os links canônicos do Letterboxd identificam filmes distintos.

## Verificações

Use Python 3 para empacotar:

```bash
npm --prefix extension test
npm --prefix extension run package
```

O pacote `extension/releases/recomendai-extension-0.5.12.zip` contém o build de produção e tem checksum SHA-256. Se instalou a partir de um ZIP, extraia o novo conteúdo na mesma pasta usada no Chrome para preservar a instalação, recarregue a extensão e atualize a página do Letterboxd.

A conferência visual foi feita em uma página de teste com dados e pôsteres sintéticos: grade de cinco colunas no desktop, sidebar separada e largura de 390px sem rolagem horizontal. Isso não representa coleta de contas reais nem validação exaustiva do site. A nova seção e seu alinhamento ainda devem ser conferidos no CSS real do Letterboxd após a atualização. Na largura de celular a coluna de controles vem antes da grade; o suporte continua sendo Chrome desktop.

Pôsteres têm substituto se falharem e as consultas de metadados são limitadas a três simultâneas. Detalhes são acessíveis por clique e teclado, sem depender de hover. Os recursos estáticos do painel são acessíveis apenas ao domínio Letterboxd para carregar o frame isolado. O worker não é exposto; mensagens continuam validadas. O clique no perfil não solicita abertura de aba ao worker.

Consulte [dados e permissões](PRIVACIDADE.md) e o [histórico técnico](../docs/historico-tecnico.md).


Na versão 0.5.1, a seção integrada reserva margem interna de 24px no desktop e 16px em larguras menores para texto e foco dos campos. O crescimento de altura do frame valida origem e token para funcionar também quando o Chromium oculta o remetente da mensagem. Conteúdo longo foi conferido com a extensão carregada em página de teste, sem rolagem interna nem corte do foco. Atualize a página do Letterboxd após recarregar a extensão.
