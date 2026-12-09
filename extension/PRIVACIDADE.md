# Dados e permissões da extensão RecomendAI

A extensão só inicia uma coleta quando você solicita. Ela lê a lista de filmes e notas visíveis do perfil escolhido; se reconhecer um indicador de privacidade, interrompe essa coleta. Não coleta senhas, cookies, diário completo ou histórico de navegação do navegador.

Coletas em andamento ficam temporariamente em `chrome.storage.session`. As coletas completas, a data, o registro mais recente do Diário público quando disponível e as recomendações são armazenados por perfil em `chrome.storage.local` no navegador. Ao abrir o painel de um perfil com coleta salva e sem esse registro, a extensão pode consultar a primeira página pública do Diário sem cookies e guardar apenas o título e o ano do filme. Use o comando de apagar dados no painel para remover os dados do perfil. As coletas completas permanecem ao reiniciar o navegador.

Ao clicar em **Gerar recomendações**, a extensão envia dois CSVs gerados em memória à API RecomendAI: notas e assistidos. Esse envio permite personalizar o resultado e excluir os assistidos identificados. O backend atual processa o histórico sem armazenamento permanente pela aplicação. Falhas podem deixar o histórico na sessão da extensão para você repetir o envio; não iniciam nova coleta automaticamente.

Metadados dos filmes recomendados vêm da API RecomendAI, que usa TMDB. A extensão mantém um cache local de metadados públicos, incluindo as URLs dos pôsteres, com validade de 24 horas e limite de 150 filmes. O cache é indexado pelo filme. Os pôsteres são carregados pelo navegador a partir de `image.tmdb.org`, com política de referência `no-referrer`. Os serviços acessados recebem dados técnicos normais da conexão, como endereço IP. O token TMDB permanece no backend.

Permissões do pacote pessoal:

- `storage`: checkpoints temporários, coletas completas por perfil e cache de metadados públicos.
- `activeTab`: identificar o perfil ao clicar no ícone.
- `alarms`: expiração e limite de espera mesmo se o worker for suspenso.
- Acesso ao domínio Letterboxd pelos content scripts: inserir a aba nos perfis reconhecidos e ler a aba dedicada de uma coleta iniciada por você. Não inicia coleta ao visitar uma página.
- `https://recomendai-ashen.vercel.app/*`: acessar a API fixa de recomendações, gêneros e detalhes. O build pessoal não acessa localhost nem aceita destinos de API arbitrários.

A seção RecomendAI carrega um frame da própria extensão dentro do Letterboxd. O HTML, JS e CSS do painel são expostos como recursos estáticos apenas ao domínio Letterboxd para permitir essa integração. O worker permanece privado; mensagens são validadas e consultas de detalhes são limitadas aos filmes recomendados. Somente a altura do conteúdo cruza a fronteira do frame por mensagem; o histórico não é enviado à página.

O botão de diagnóstico gera um arquivo contendo apenas versão, estado e contagens agregadas. Não inclui títulos, filmes, notas individuais, usuário ou HTML. Não há telemetria ou sincronização de histórico implementada pela extensão. Uma publicação futura na loja exigirá revisar este documento conforme o serviço e as permissões efetivamente publicados.
