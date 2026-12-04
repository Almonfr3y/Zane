# Motor de IA local com Ollama

Data: 2026-12-04. Projeto 1 de 4 do plano "Zane com IA própria".

## Por que

O Zane hoje depende do Claude (API da Anthropic) para tudo o que não está
no cache nem na memória. O dono do projeto quer uma IA local por quatro
motivos, todos com o mesmo peso:

- **custo**: nenhuma conta de API para o uso do dia a dia;
- **privacidade**: nada sai do PC sem o usuário escolher;
- **offline**: o Zane funciona sem internet;
- **ser dono e aprender**: um modelo próprio, que depois será treinado.

O objetivo final é um assistente pessoal para tarefas domésticas: ler e
resumir e-mails e mensagens do WhatsApp, adicionar eventos ao calendário e
outras desse tipo. O caminho foi dividido em quatro projetos, nesta ordem:

1. **Motor Ollama** (este documento): o Zane passa a responder com um modelo
   local.
2. Ferramentas: calendário e e-mail (Google Calendar e Gmail), com o modelo
   chamando ferramentas.
3. WhatsApp: separado por não haver API oficial para número pessoal.
4. Fine-tuning no Google Colab, para ensinar o modelo a usar as ferramentas
   do Zane em português. Vem por último porque os exemplos de treino seguem
   o formato das ferramentas.

## Metas

- Instalação nova: o Zane funciona por completo sem chave da Anthropic,
  usando o Ollama.
- `motor_ia` escolhe o motor: `ollama` (padrão) ou `claude`. Dá para mudar
  pelo painel de Configurações e por comando ("configure motor_ia para
  claude").
- Com `motor_ia=ollama`, nenhuma chamada sai do PC. A única exceção é a
  pesquisa web (Tavily), que continua opcional e desligada de fábrica.
- Quando o Ollama não está pronto, o usuário recebe uma mensagem clara
  dizendo o que fazer, em vez de erro 500.
- O Zane baixa sozinho o modelo do Ollama e mostra o progresso no painel.

## Não-metas (ficam para depois)

- Chamada de ferramentas (function calling): é o projeto 2. Mesmo assim, o
  cliente do Ollama usa `/api/chat` para que o projeto 2 possa acrescentar
  `tools` sem reescrever nada.
- Fine-tuning: é o projeto 4.
- Embutir o Ollama no instalador do Zane.
- Mostrar a resposta aos poucos (streaming) no chat.
- Suporte a LM Studio, llama.cpp ou outros servidores.
- Atualizar o `app/` de quem já instalou o Zane pelo instalador. O app
  desktop copia `app/` só na primeira abertura e nunca mais sobrescreve
  (`desktop/first-run-copy.js`), para preservar auto-modificações
  aprovadas. Quem já tem o Zane instalado recebe a versão nova apagando a
  pasta do backend (no Linux, `~/.config/Zane/ZaneBackend`) e abrindo o app
  de novo. Um atualizador seguro fica para um projeto separado.

## Anti-metas (seria um fracasso mesmo funcionando)

- Usar o Claude por baixo dos panos quando o Ollama falha. Com
  `motor_ia=ollama`, o Zane **nunca** chama a Anthropic, nem como reserva.
- O app continuar travado na primeira abertura esperando uma chave da
  Anthropic.
- Instalações antigas pararem de funcionar depois de atualizar.

## Restrições

- PC de desenvolvimento: Intel UHD integrada, sem GPU dedicada, 11 GB de
  RAM. O modelo roda só no processador.
- O app é distribuído com instaladores para Linux, Windows e macOS, com um
  Python portátil embutido. Dependências novas pesam no build dos três.
- Os testes rodam 100% offline (`tests/conftest.py`). O Ollama é simulado
  nos testes automatizados.
- O modelo de embeddings da memória (~240 MB) já é baixado uma única vez, no
  primeiro uso. Isso não muda: depois do primeiro uso com internet, tudo
  funciona offline.

## Abordagens consideradas

- **A) HTTP direto no Ollama com `requests` (escolhida).** A API local
  (`/api/chat`) já aceita ferramentas, e o `requests` já é dependência do
  Zane. Nada novo entra no instalador, e é fácil de simular nos testes.
- B) Biblioteca oficial `ollama` para Python. Código um pouco mais limpo,
  mas é mais uma dependência a empacotar nos três sistemas para poupar umas
  30 linhas.
- C) API compatível com OpenAI, via o pacote `openai`. Permitiria trocar de
  servidor no futuro, mas traz um pacote grande por uma flexibilidade que
  ninguém pediu.

O dono escolheu a A.

Também ficou decidido como o Ollama chega ao PC: o usuário instala o Ollama
uma vez (pacman no Linux, instalador oficial no Windows e no Mac), e o Zane
detecta se ele está rodando e baixa o modelo sozinho.

## Design

### Decisões do dono

- Local por padrão. O Claude continua como opção, desligado de fábrica.
- Abordagem A (HTTP com `requests`).
- O usuário instala o Ollama, e o Zane baixa o modelo.
- Só instalações novas (e quem roda pelo código-fonte) recebem esta versão
  por enquanto. Ninguém além do dono usa o Zane instalado hoje.

### Decisões minhas (para revisão)

1. **Modelo padrão: `qwen2.5:3b`.** É bom em português, roda no processador
   com 11 GB de RAM e o Unsloth dá suporte ao treino dele no Colab (projeto
   4). O modelo fica numa configuração (`modelo_ollama`), então trocar para
   `qwen2.5:1.5b`, se ficar lento, é só mudar o valor.
2. **Onde fica o código:**
   - `app/ia_local.py`: cliente do Ollama. Funções `perguntar(prompt,
     system, context)`, `status()` e `baixar_modelo()`.
   - `app/external_ai.py`: continua sendo o cliente do Claude, sem mudanças
     de comportamento.
   - `app/motor_ia.py`: função `perguntar(prompt, system=None,
     context="")`, com a mesma assinatura de `ask_external_ai`. Ela lê
     `motor_ia` e chama o cliente certo. Os cinco lugares que hoje chamam
     `external_ai.ask_external_ai` (orchestrator, self_critique,
     intent_router, web_research, self_modification) passam a chamar
     `motor_ia.perguntar`. Os testes que fazem monkeypatch em
     `external_ai.ask_external_ai` passam a fazer em `motor_ia.perguntar`.
3. **Configurações novas** (em `DEFAULT_SETTINGS`, com texto de ajuda no
   painel em pt-BR e en):
   - `motor_ia`: `ollama` (padrão) ou `claude`. Qualquer outro valor é
     recusado por `set_setting` com uma mensagem clara.
   - `modelo_ollama`: `qwen2.5:3b`.
   - Endereço do Ollama: variável de ambiente `OLLAMA_URL`, padrão
     `http://localhost:11434`. Fica no `.env` e não no painel, porque mudar
     isso é raro e técnico.
4. **Quem já tem chave da Anthropic continua no Claude.** Na migração, se
   `motor_ia` ainda não existe no banco e já há uma `ANTHROPIC_API_KEY`
   salva, grava `motor_ia=claude`. Sem chave, grava `ollama`. Assim ninguém
   que atualiza fica sem respostas até instalar o Ollama (anti-meta
   "instalações antigas pararem de funcionar"). As notas de versão explicam
   como passar para o modelo local. *(Revisado depois do revisor: antes
   todo mundo ia para `ollama`.)*
5. **Chamada ao Ollama:** `POST /api/chat` com `stream: false`, uma mensagem
   `system` e uma `user`. O formato do prompt com contexto é o mesmo de hoje
   (rótulos do i18n). `options.num_predict = 1024`, igual ao `max_tokens`
   atual, e `options.num_ctx = 8192`, para que o contexto (histórico e
   memórias) não seja cortado pelo padrão menor do Ollama. Timeouts: 5 s para conectar e 300 s para a resposta, porque um
   modelo de 3B no processador é lento.
6. **Erros do Ollama** viram exceções com tipo próprio
   (`OllamaIndisponivel`, `ModeloNaoBaixado`, `TempoEsgotado`). O
   orquestrador transforma cada uma numa resposta com `source="erro_motor"`
   e um texto do i18n que diz o que fazer ("o Ollama não está rodando:
   instale em … ou abra o app"; "o modelo ainda não foi baixado: abra o
   painel"). Nunca cai para o Claude.
7. **Como as respostas são registradas:**
   - Ollama: `route="local"`, `source="ia_local"`, metadado da memória
     `origem="ia_local"`.
   - Claude: continua `route="external"`, `source="external"`.
   - O limite diário de chamadas (`limite_chamadas_externas_dia`) e a
     contagem em `/usage` valem só para o Claude, porque existem para
     controlar custo. Chamadas ao Ollama não contam.
   - `usar_ia_externa` continua com o mesmo nome e passa a significar "pode
     recorrer ao motor de IA quando a memória não tem resposta". O texto de
     ajuda no painel é atualizado. Renomear a chave quebraria instalações
     antigas sem ganho real.
   - O painel ganha a origem `ia_local` ("IA local").
8. **Auto-crítica e roteamento inteligente continuam ligados por padrão**,
   rodando no motor escolhido, com estes ajustes:
   - **O roteamento inteligente passa para depois do cache e da memória.**
     Hoje ele roda antes, em toda mensagem nova. Com um modelo de 3B no
     processador, isso faria até perguntas que a memória responde na hora
     esperarem o modelo. A regex de configuração continua em primeiro lugar.
   - **O roteamento inteligente não pode mudar `motor_ia`.** Se um modelo
     pequeno entender errado uma frase como "mude `motor_ia` para `claude`",
     as conversas passariam a sair do PC sem o usuário escolher. `motor_ia`
     só muda pelo painel ou por comando explícito reconhecido pela regex
     ("configure motor_ia para claude").
   - **Uma falha na auto-crítica não derruba a resposta.** Hoje uma exceção
     ali vira erro 500. Passa a ser registrada em `error_log`, e o usuário
     recebe o rascunho sem revisão.
   - **Critério de desempenho:** no teste manual neste PC, mede-se o caminho
     inteiro de uma pergunta nova (roteamento + resposta + auto-crítica). Se
     passar de 30 s, a auto-crítica passa a vir desligada por padrão quando
     `motor_ia=ollama`, e isso volta para revisão.
9. **Auto-modificação de código exige o Claude.** Um modelo de 3B gera código
   ruim. Com `motor_ia=ollama`, `/self-modify/generate` responde com uma
   mensagem clara ("ative o Claude em Configurações para gerar mudanças de
   código") em vez de gerar. Aprovar, rejeitar e reverter mudanças já
   existentes continua funcionando.
10. **Primeira abertura** (substitui o assistente que pede a chave da
    Anthropic):
    - `GET /setup-info` deixa de usar a chave da Anthropic para decidir o
      primeiro uso. Passa a devolver o estado do motor: `motor_ia`,
      `ollama_rodando`, `modelo_baixado`, `progresso_download` e
      `anthropic_configurada`. Continua sem autenticação, como hoje.
    - Tela de boas-vindas com `motor_ia=ollama`:
      - Ollama não está rodando: instruções por sistema (Linux: `sudo pacman
        -S ollama` e `systemctl enable --now ollama`, com link para outras
        distros; Windows e Mac: link do instalador oficial) e um botão
        "Verificar de novo".
      - Ollama rodando sem o modelo: botão "Baixar modelo (~1,9 GB)" e uma
        barra de progresso.
      - Pronto: entra no painel normal.
    - Com `motor_ia=claude` e sem chave, aparece o formulário de chave de
      hoje.
    - O painel mostra um aviso discreto (não bloqueante) enquanto o motor
      não está pronto, para quem pular a tela.
11. **Download do modelo:** `POST /ollama/baixar-modelo` (com
    autenticação) dispara `POST /api/pull` do Ollama numa thread em segundo
    plano e retorna na hora. O progresso (bytes baixados e total) fica em
    memória no processo, e o painel consulta `GET /ollama/status` a cada
    2 segundos. `GET /ollama/status` fica fora do limite de requisições por
    IP; sem isso, a consulta gastaria metade do limite padrão de 60 por
    minuto. Uma segunda chamada enquanto um download está em andamento
    não abre outro. Se o download falhar, o erro aparece no status e o
    botão volta.
12. **Chave da Anthropic nas Configurações:** um campo "Chave da Anthropic"
    na aba Configurações usa o `POST /setup` atual, ajustado para permitir
    trocar uma chave já salva. Salvar a primeira chave continua sem
    autenticação, como hoje. Trocar uma chave já salva exige a chave de
    acesso local (`X-API-Key`), para que nenhum outro processo no PC troque
    a chave sem autorização. A chave nunca volta para o painel. `GET
    /setup-info` diz só se ela existe.
13. **Diagnóstico:** `/diagnostics` passa a incluir o estado do Ollama
    (rodando, modelo, versão do Ollama, se der para obter).

### Testes

- **Unitários, offline, com `requests` simulado:** `ia_local` (resposta
  normal; Ollama fora do ar; modelo ausente; tempo esgotado; corpo
  inesperado), `motor_ia` (escolhe o cliente certo; valor inválido
  recusado), orquestrador (`source="ia_local"`; `erro_motor` sem tocar no
  Claude; o limite diário ignora o Ollama), `/setup-info` e o download
  (progresso; download duplicado não inicia outro; falha). A suíte inteira
  continua passando.
- **Teste manual neste PC:** instalar o Ollama, abrir o app do zero, passar
  pela tela de boas-vindas, baixar o modelo e conversar. Medir o tempo de
  resposta com e sem auto-crítica (critério da decisão 8). Desligar o
  Ollama no meio e conferir a mensagem. Trocar para `claude` e voltar.
  Confirmar, com a rede desligada, que uma pergunta nova é respondida.
- Rodar os testes a cada etapa do plano, não só no fim.

### Documentação

README (o Zane não exige mais chave da Anthropic, e o Ollama é requisito),
`docs/funcionalidades.md`, `docs/desenvolvimento.md` e uma nota de versão
nova em `docs/notas-de-versao/` explicando a mudança de padrão e que, para
receber a versão nova num Zane já instalado, é preciso apagar a pasta do
backend (o que apaga também memória e configurações; fazer backup pelo menu
antes).

## Fica a critério de quem constrói

- Nomes internos de funções e de exceções, e como organizar os testes.
- O visual exato da tela de boas-vindas, desde que siga o estilo atual do
  painel.
- Os textos exatos do i18n, desde que digam o que fazer.
