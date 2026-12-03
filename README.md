# Zane — Agente de IA pessoal (app desktop)

[![CI](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml/badge.svg)](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml)

Zane é um agente de IA pessoal que roda **inteiramente no computador do
cliente**, como app desktop nativo (Windows/macOS/Linux) - resolve o que
conseguir sozinho (configurações, memória já conhecida) e só recorre a uma
IA externa (Claude) quando realmente precisa. Tudo o que ele aprende fica
guardado localmente, na pasta de dados do próprio usuário.

## O que já está pronto (fase 5)

- **Painel web** (`app/static/index.html`, servido em `/`) — onboarding
  sem fricção: conectar com a API key, conversar com o Zane, ajustar
  configurações, pesquisar memória/web e acompanhar uso/licença, tudo sem
  terminal. Veja a seção "Painel web" abaixo.
- **Configurações editáveis por comando** (`app/config.py`) — base pronta
  para "Zane deve poder alterar as próprias configurações diretamente por
  comando de voz". O orquestrador já entende frases como:
  - "configure idioma para inglês"
  - "qual é a configuração de idioma"
- **Banco de dados próprio** (`app/database.py`, SQLite) — responde à
  pergunta "Zane tem banco de dados próprio?": sim, local e seu.
- **Memória de conhecimento** (`app/memory.py`, ChromaDB) — guarda o que o
  Zane aprende e consulta antes de decidir se precisa de ajuda externa.
- **Orquestrador** (`app/orchestrator.py`) — decide: resolver local,
  usar memória existente, ou chamar a IA externa.
- **Conexão com IA externa** (`app/external_ai.py`) — só é chamada quando
  necessário, e nunca guarda nada do lado de fora.
- **Servidor** (`app/main.py`, FastAPI) — expõe o Zane via API HTTP.
- **Auto-aprimoramento por feedback** (`app/self_improvement.py`) — o Zane
  ajusta sozinho o quanto confia na própria memória, com base no que você
  avalia. Veja a seção "Auto-aprimoramento" abaixo.
- **Auto-crítica antes de responder** (`app/self_critique.py`) — toda
  resposta vinda da IA externa passa por uma segunda revisão crítica antes
  de chegar até você. Veja a seção "Auto-crítica" abaixo.
- **Ajuste automático de estratégia** (`app/strategy.py`) — o Zane analisa
  o panorama geral dos próprios logs e muda comportamentos maiores por
  conta própria (ex: religar a IA externa, mandar mais contexto). Veja a
  seção "Ajuste de estratégia" abaixo.
- **Auto-modificação de código com aprovação humana** (`app/self_modification.py`)
  — o Zane pode propor e testar mudanças no próprio código, mas NUNCA as
  aplica sem uma aprovação humana explícita. Veja a seção
  "Auto-modificação de código" abaixo.
- **Pesquisa na web com avaliação de confiabilidade** (`app/web_research.py`)
  — o Zane busca múltiplas fontes na internet, compara o que dizem entre
  si, e conclui com um nível de confiança explícito. Veja a seção
  "Pesquisa na web" abaixo.
- **Controle de custo de API** — um limite diário de chamadas à IA
  externa protege o cliente contra um bug, loop ou uso indevido que
  dispare a conta dele, mesmo usando a própria chave Anthropic. Veja a
  seção "Controle de custo" abaixo.
- **Observabilidade básica** (`app/logging_config.py`, `app/database.py`)
  — logs estruturados em arquivo, captura de erros não tratados, e um
  endpoint/aba de diagnóstico com saúde da instância. Veja a seção
  "Observabilidade" abaixo.
- **Backup e restauração do conhecimento** (menu "Zane" → "Fazer backup
  agora"/"Restaurar backup…") — protege o banco de dados e a memória
  vetorial contra perda de disco. Veja a seção "Backup e restauração"
  abaixo.
- **Aviso de expiração de licença** — o Zane avisa (no log, na API e no
  painel) quando a licença está perto de vencer, em vez de simplesmente
  parar de funcionar sem aviso. Veja a seção "Licenciamento" para detalhes.
- **Resiliência sem internet** — o modelo de embeddings da memória
  vetorial é cacheado durante a construção do instalador, não na primeira
  execução do cliente; e o orquestrador degrada com elegância (em vez de
  quebrar) se a memória ficar indisponível por qualquer motivo. Veja a
  seção "Resiliência sem internet" abaixo.
- **Cache de respostas repetidas** — perguntas idênticas não disparam de
  novo pesquisa web + IA externa + auto-crítica - a resposta vem na hora,
  de um cache com validade configurável. Veja a seção "Cache de
  respostas" abaixo.
- **Testes automatizados** (`tests/`) — suíte pytest cobrindo as camadas
  mais sensíveis: licenciamento, autenticação, rate limit, e os gates de
  aprovação/reversão de auto-modificação de código. Veja a seção "Testes
  automatizados" abaixo.
- **Concorrência de escrita no SQLite** — modo WAL + `busy_timeout` em
  toda conexão, absorvendo picos de uso concorrente sem erro. Veja a
  seção "Concorrência" abaixo para os limites reais disso.
- **Memória de curto prazo (contexto de conversa)** — o Zane lembra das
  últimas mensagens da conversa atual, então "e sobre isso, o que você
  acha?" faz sentido em vez de cada comando ser tratado isoladamente.
  Veja a seção "Memória de curto prazo" abaixo.
- **Internacionalização (i18n)** — o Zane responde, gera prompts de
  sistema e reconhece comandos em português ou inglês (configurável), e o
  painel web tem um seletor de idioma próprio. Veja a seção
  "Internacionalização" abaixo.
- **Roteamento de intenção mais inteligente** — quando a regex não
  reconhece um comando de configuração dito de forma natural, uma
  classificação leve (e cacheada) pela IA tenta entender a intenção antes
  de tratar como pergunta comum. Veja a seção "Roteamento de intenção"
  abaixo.

## Painel web

Depois de instalar, é só abrir o app Zane normalmente (ícone no
desktop/menu do sistema) - a própria janela do app já carrega o painel,
sem precisar abrir navegador nem colar nada: a chave de acesso local é
detectada e conectada automaticamente no primeiro start. A partir daí:

- **Conversar** - chat com o Zane. Cada resposta mostra de onde veio
  (configuração, memória, IA externa), um indicador visual de confiança
  quando aplicável, e botões 👍/👎 para dar feedback (alimenta o ciclo de
  auto-aprimoramento automaticamente).
- **Configurações** - todas as configurações do Zane, editáveis ali
  mesmo, com uma explicação de uma linha para cada uma. Sem `curl`, sem
  editar arquivo.
- **Memória & pesquisa** - busca no que o Zane já sabe, e pesquisa na web
  com múltiplas fontes (se `SEARCH_API_KEY` estiver configurada).
- **Uso & licença** - status da licença, quantas chamadas à IA externa
  já foram feitas hoje (e o limite, se houver), e o histórico de mudanças
  de estratégia que o próprio Zane decidiu fazer.

A chave fica salva só no navegador (não é enviada a lugar nenhum além da
própria instância). "Trocar chave de acesso" limpa isso localmente, útil
se você for acessar outra instância do Zane do mesmo navegador.

O painel é um arquivo HTML único, sem dependências externas (nenhuma
fonte/CDN carregada da internet) - continua funcionando mesmo em rede
sem acesso externo.

## Auto-aprimoramento (feedback + ajuste de confiança)

Toda resposta do Zane retorna um `command_id`. Você pode avaliar essa
resposta chamando `/feedback`:

```bash
curl -X POST http://localhost:8000/feedback \
  -H "Content-Type: application/json" \
  -d '{"command_id": 1, "rating": -1}'
```

`rating`: `1` (boa resposta), `-1` (ruim), `0` (neutra).

O que acontece com esse feedback:

- Se a resposta veio da **memória** (`source: memory_hit`), a memória usada
  ganha ou perde confiança. Memórias com **3 feedbacks negativos** seguidos
  são **esquecidas automaticamente** (removidas da base) — o Zane
  "desaprende" o que estava errado, sem você precisar editar nada à mão.
- O **limiar de similaridade** (`limiar_memoria`) é recalculado a partir das
  últimas avaliações: muitos negativos → o Zane fica mais exigente para
  usar memória (passa a recorrer mais à IA externa); quase só positivos →
  o Zane fica mais confiante e resolve mais coisas sozinho, sem custo de
  API externa.

Isso é o ciclo completo de auto-aprimoramento: **mais feedback bom = mais
autonomia local; mais feedback ruim = mais cautela e mais delegação.**

## Auto-crítica antes de responder

Toda vez que o Zane precisa recorrer à IA externa, a resposta passa por
duas etapas:

1. **Rascunho** — a IA externa responde à pergunta normalmente.
2. **Revisão crítica** — uma segunda chamada pede pra revisar esse
   rascunho: "essa resposta está correta e completa?". Se houver erro, a
   resposta final já vem corrigida — você só vê o resultado revisado.

O campo `revisado_por_autocritica` no retorno de `/command` te diz se a
resposta sofreu correção nessa etapa. Isso também fica salvo na memória
(`metadata.revisado_por_autocritica`), então você pode rastrear quais
conhecimentos já passaram por essa segunda checagem.

Como isso custa uma chamada extra de API (mais lento, mais caro), pode
desativar quando quiser velocidade em vez de rigor:

```bash
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" \
  -d '{"key": "autocritica_ativa", "value": "false"}'
```

## Ajuste automático de estratégia

Enquanto `self_improvement.py` ajusta coisas pontuais (uma memória
específica, o limiar de similaridade), `strategy.py` olha o **panorama
geral** dos logs a cada feedback recebido e pode mudar comportamentos
maiores, sozinho:

- **Religar a IA externa automaticamente** — se você desativou
  `usar_ia_externa` e o Zane está recusando responder (`source: no_route`)
  e isso está gerando feedback negativo, ele liga a IA externa de volta
  por conta própria. A lógica: não faz sentido continuar "mudo" se isso
  está te frustrando.
- **Mandar mais ou menos contexto pra IA externa** — se as respostas
  externas estão saindo mal, o Zane aumenta `memoria_contexto_qtd` (manda
  mais memórias relevantes como contexto, ajudando o modelo a acertar
  mais). Se estão quase sempre boas, reduz - mais rápido e mais barato.

Toda mudança fica registrada e auditável:

```bash
curl http://localhost:8000/strategy-log
```

## Auto-modificação de código (com humano obrigatório no circuito)

Esta é a única camada que toca no código-fonte do Zane, e por isso segue
regras mais rígidas que todas as outras. **O Zane nunca aplica uma mudança
de código sozinho** — em nenhuma circunstância, mesmo que os testes
passem. Fluxo:

1. **Gerar ou propor** uma mudança:
   ```bash
   # Pedir para a IA externa redigir a mudança
   curl -X POST http://localhost:8000/self-modify/generate \
     -H "Content-Type: application/json" \
     -d '{"file_path": "app/config.py", "instruction": "adicionar um comentário explicando o limiar_memoria"}'

   # OU enviar você mesmo o conteúdo já pronto
   curl -X POST http://localhost:8000/self-modify/propose \
     -H "Content-Type: application/json" \
     -d '{"file_path": "app/config.py", "new_content": "...", "description": "..."}'
   ```
   Em ambos os casos, a mudança é **testada automaticamente num projeto
   copiado e isolado** (sandbox) - nunca no código que está de pé. O teste
   verifica sintaxe; não substitui revisão humana do que mudou.

2. **Revisar pendências**:
   ```bash
   curl http://localhost:8000/self-modify/pending
   curl http://localhost:8000/self-modify/1   # ver o diff completo da mudança 1
   ```

3. **Aprovar** (só funciona se o teste de sandbox passou, e exige identificar quem aprovou):
   ```bash
   curl -X POST http://localhost:8000/self-modify/approve \
     -H "Content-Type: application/json" \
     -d '{"change_id": 1, "approved_by": "seu_nome"}'
   ```
   Isso faz backup do arquivo anterior em `data/code_backups/` e só então
   sobrescreve o arquivo real. **Reinicie o `uvicorn`** depois de aprovar
   para a mudança valer.

4. **Ou rejeitar**:
   ```bash
   curl -X POST http://localhost:8000/self-modify/reject \
     -H "Content-Type: application/json" \
     -d '{"change_id": 2, "motivo": "introduz um bug"}'
   ```

5. **Reverter, se algo já aplicado deu errado** - um comando único, sem
   precisar localizar o backup manualmente em `data/code_backups/`:
   ```bash
   # Reverte a mudança mais recente aplicada em todo o projeto
   curl -X POST http://localhost:8000/self-modify/revert \
     -H "Content-Type: application/json" -H "X-API-Key: SEU_API_KEY" \
     -d '{"revertido_por": "seu_nome"}'

   # Ou só num arquivo específico
   curl -X POST http://localhost:8000/self-modify/revert \
     -H "Content-Type: application/json" -H "X-API-Key: SEU_API_KEY" \
     -d '{"file_path": "app/config.py", "revertido_por": "seu_nome"}'

   # Ver o histórico de mudanças aplicadas/revertidas
   curl http://localhost:8000/self-modify/applied/list -H "X-API-Key: SEU_API_KEY"
   ```
   A reversão também tira um backup do estado atual antes de restaurar o
   anterior - ou seja, a própria reversão pode ser desfeita se necessário.
   Só é permitido reverter a mudança mais recente aplicada num arquivo
   (reverter uma mais antiga poderia sobrescrever um estado mais novo e
   legítimo sem aviso) - se tentar, o Zane recusa e diz qual é a correta.

Restrições de segurança embutidas:
- Só é permitido propor mudanças dentro da pasta `app/` (nunca em
  `.env`, infraestrutura, etc).
- Uma mudança com erro de sintaxe (`tested_fail`) **não pode** ser
  aprovada - o sistema recusa antes mesmo de chegar à etapa humana.
- `approve_change`/`revert_change` exigem um `approved_by`/`revertido_por`
  não vazio - não existe um caminho "aprovar/reverter automaticamente".
- Só é possível reverter a mudança **mais recente** aplicada em cada
  arquivo - evita desfazer a coisa errada por engano.
- O teste em sandbox cobre apenas sintaxe. **Revise o diff manualmente**
  antes de aprovar; isso não substitui testes funcionais reais.

## Licenciamento, autenticação e limite de uso (modelo de venda)

O Zane agora está preparado para ser vendido como produto self-hosted
(cada cliente roda sua própria instância, com seus próprios dados e sua
própria chave da Anthropic - ninguém, nem você, vê os dados do cliente).

**Licença** — toda instância exige uma `LICENSE_KEY` válida no `.env`.
Ela é gerada por você com as ferramentas do vendedor (fora deste pacote -
veja `zane_vendor_tools/`, que NÃO deve ser distribuído a clientes) e
verificada 100% offline via assinatura criptográfica (Ed25519), **a cada
requisição** (não só no startup - então a licença expira no momento
certo, mesmo num servidor de pé há dias). Sem licença válida, a API
responde `402` em tudo, exceto `/health` e `/license-status`.

**Aviso de expiração** — quando faltam `LICENSE_WARNING_DAYS` dias (padrão
7) para a licença vencer, o Zane avisa no log de startup, em
`/license-status` (campos `dias_restantes` e `aviso_expiracao`), em
`/diagnostics`, e com destaque visual no painel (topbar e aba "Uso &
licença") - para o cliente nunca ser pego de surpresa com a API fora do
ar por uma licença vencida sem aviso.

**Autenticação local** — toda requisição (exceto `/health`) exige o
header `X-API-Key` com o valor de `API_KEY` definido no `.env` do cliente.
Sem isso, qualquer dispositivo na mesma rede do servidor poderia acessar
configurações e memória de outra pessoa.

**Limite de uso (rate limiting)** — protege contra força bruta na API key
e contra sobrecarga: `RATE_LIMIT_PER_MINUTE` (padrão 60) limita
requisições por IP de origem, por minuto. Excedeu? `429`.

```bash
curl http://localhost:8000/license-status   # não exige API key
```

## Instalação (app desktop)

O Zane é distribuído como app desktop nativo (Windows, macOS e Linux),
construído com Electron. O cliente baixa o instalador (`.exe`/`.dmg`/
`.AppImage`/`.deb`), instala e abre o Zane como qualquer outro programa -
sem Docker, sem terminal, sem editar arquivo nenhum na mão.

No primeiro start, o app pede a `ANTHROPIC_API_KEY` (mesmo wizard de
sempre, agora dentro da janela do app) e já vem com a licença padrão
embutida. Os dados do cliente (banco SQLite, memória vetorial, backups,
logs) ficam numa pasta própria por usuário do sistema operacional -
acessível pelo menu "Zane" → "Abrir pasta de dados" dentro do app:

- Windows: `%APPDATA%/Zane/ZaneBackend`
- macOS: `~/Library/Application Support/Zane/ZaneBackend`
- Linux: `~/.config/Zane/ZaneBackend`

Internamente, o app sobe o mesmo backend FastAPI de sempre (via um Python
portátil embutido no instalador - o cliente não precisa ter Python
instalado) escutando só em `127.0.0.1`, numa porta local escolhida
automaticamente, e abre a janela do app apontando pra ele. Veja
`desktop/README` (a construir) para como gerar os instaladores; em
resumo:

```bash
cd desktop
npm install
desktop/build-scripts/fetch-python.sh x86_64-unknown-linux-gnu   # ou outro triple
desktop/build-scripts/vendor-python.sh x86_64-unknown-linux-gnu
npm start          # roda em modo desenvolvimento
npm run dist:linux # gera o instalador (AppImage/deb) - mac/win têm scripts equivalentes
```

Como o app só escuta em `127.0.0.1` (nunca exposto à rede), não existe
tráfego para proteger com TLS - é sempre um processo local conversando
consigo mesmo, como qualquer app desktop.

## Pesquisa na web com avaliação de confiabilidade

O Zane pode buscar na internet, comparar o que múltiplas fontes dizem, e
concluir com um nível de confiança explícito - em vez de responder com
certeza algo que as fontes não sustentam.

**Configuração:** crie uma conta na [Tavily](https://tavily.com) (API de
busca pensada para agentes de IA) e coloque a chave em `SEARCH_API_KEY`
no `.env`. Sem essa chave, o Zane simplesmente volta a responder com a IA
externa sem pesquisar (sem quebrar nada).

**Uso explícito** - pesquisa dedicada, sempre retorna as fontes:
```bash
curl -X POST http://localhost:8000/research \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"text": "qual a taxa Selic atual"}'
```

```json
{
  "resposta": "...",
  "confianca": "alta|media|baixa",
  "fontes_concordam": true,
  "observacao": "nota sobre o nível de consenso entre as fontes",
  "fontes": [{"titulo": "...", "url": "...", "trecho": "..."}]
}
```

**Uso automático no `/command`** - ative globalmente:
```bash
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" -H "X-API-Key: SEU_API_KEY" \
  -d '{"key": "pesquisa_web_ativa", "value": "true"}'
```
Com isso ligado, toda vez que o Zane recorrer à IA externa, ele primeiro
busca na web, sintetiza as fontes, e só então passa pela auto-crítica
(camada 3) antes de responder e guardar na memória - com `confianca` e
`fontes_concordam` salvos junto, para você rastrear depois quais
conhecimentos vieram de pesquisa bem ou mal embasada.

**Como a avaliação de confiabilidade funciona:** a IA externa recebe as
fontes brutas (título, URL, trecho) e é instruída a dar mais peso a sites
institucionais/oficiais e menos peso a fontes fracas (blogs sem autoria,
conteúdo destoante), assinalando `confianca: baixa` sempre que as fontes
discordarem ou forem insuficientes - em vez de "inventar" um consenso que
não existe.

## Controle de custo de API

Mesmo com o cliente usando a própria chave da Anthropic (sem risco
financeiro pra você, o vendedor), vale proteger o **cliente** contra um
bug, loop, ou uso indevido por terceiros na rede dele que dispare a conta
sem controle.

```bash
# Define um limite de 50 chamadas à IA externa por dia (0 = sem limite)
# - via .env: LIMITE_CHAMADAS_EXTERNAS_DIA=50 (lido automaticamente no startup)
# - ou em runtime:
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" -H "X-API-Key: SEU_API_KEY" \
  -d '{"key": "limite_chamadas_externas_dia", "value": "50"}'

# Acompanhar o consumo do dia:
curl http://localhost:8000/usage -H "X-API-Key: SEU_API_KEY"
```

```json
{"chamadas_externas_hoje": 12, "limite_diario": 50, "limite_atingido": false}
```

Quando o limite é atingido, o Zane **nem chega a chamar a IA externa** -
ele intercepta antes, responde explicando que o limite do dia foi
atingido, e sugere ajustar a configuração. O limite reseta à meia-noite
(UTC), já que é contado a partir do próprio histórico de comandos
(`command_log`), sem precisar de nenhuma tabela ou contador extra.

## Observabilidade

Três camadas, pensadas pra você (vendedor/dono) conseguir diagnosticar
problemas numa instância de cliente sem precisar acessar o servidor dele.

**1. Logs estruturados em arquivo** (`ZaneBackend/data/logs/zane.log`,
formato JSON, um por linha, com rotação automática em 5MB - acessível pelo
menu "Zane" → "Abrir pasta de dados"):
```bash
tail -f ZaneBackend/data/logs/zane.log | jq   # arquivo, filtrável com jq
```
Erros do próprio processo Electron (ex: backend que não subiu) ficam em
`ZaneBackend/data/logs/electron-backend.log`, no mesmo diretório.

**2. Captura de erros não tratados** - qualquer exceção inesperada é
registrada (no log e no banco) com stack trace completo, e o cliente
recebe uma resposta genérica e segura em vez de um erro cru. Falhas
específicas (ex: IA externa fora do ar, chave inválida) já têm tratamento
dedicado no orquestrador, com mensagem clara para quem está usando.

**3. Diagnóstico da instância** - via painel (aba "Diagnóstico") ou API:
```bash
curl http://localhost:8000/diagnostics -H "X-API-Key: SUA_CHAVE"
curl http://localhost:8000/diagnostics/errors -H "X-API-Key: SUA_CHAVE"
```
Mostra versão, uptime, se o banco e a memória vetorial estão acessíveis,
espaço em disco usado, quantos erros ocorreram nas últimas 24h, e a
licença atual - tudo em uma chamada.

## Backup e restauração

O banco de dados (SQLite) e a memória vetorial (ChromaDB) guardam todo o
"conhecimento" acumulado do Zane. Sem backup, perder o disco significa
perder isso por completo.

**Fazer backup:** menu "Zane" → "Fazer backup agora". Gera um `.zip` com
timestamp em `ZaneBackend/backups/` (ex: `zane-backup-20260716-030000.zip`),
contendo `zane.db` e a pasta `memory/`.

**Restaurar:** menu "Zane" → "Restaurar backup…", escolha o `.zip`.
Pede confirmação (sobrescreve os dados atuais), para o backend, restaura,
e reinicia - tudo pela própria janela do app, sem terminal.

> O backup roda com o Zane de pé (não interrompe o app). Para uma cópia
> garantidamente consistente (sem nenhuma escrita em andamento), feche o
> app antes de copiar manualmente a pasta `ZaneBackend/data/` para outro
> lugar.

## Resiliência sem internet

A memória vetorial (ChromaDB) usa um modelo de embeddings (`all-MiniLM-L6-v2`,
formato ONNX) que, por padrão, é baixado da internet **na primeira vez que
é usado**. Em redes restritas ou ambientes sem internet, isso falha bem na
cara do cliente - foi exatamente esse problema que apareceu durante o
desenvolvimento deste projeto.

**Como o Zane evita isso:**

1. **Cache durante o build do instalador, não no runtime do cliente** -
   `desktop/build-scripts/warmup-chromadb.sh` já "esquenta" esse modelo
   durante a geração do instalador (quando normalmente há internet
   disponível, na máquina/CI que builda o app), e o cache resultante vai
   embutido no pacote (`extraResources`). Depois disso, **nenhuma** chamada
   de rede é feita para usar a memória no computador do cliente -
   confirmamos isso diretamente no código-fonte do ChromaDB: ele só baixa
   se os arquivos do modelo não existirem ainda no cache.

2. **Se até a máquina de build não tiver internet** - o Zane volta a
   tentar baixar na primeira execução real do cliente, como seria sem essa
   camada. Nesse caso, rode `warmup-chromadb.sh` numa máquina com internet
   antes de empacotar o instalador final.

3. **Degradação elegante em tempo de execução** - mesmo que a memória
   vetorial falhe por qualquer outro motivo, o orquestrador não quebra o
   pipeline: ele segue sem memória (loga o erro, registra em
   `/diagnostics`) e ainda assim entrega a resposta da IA externa
   normalmente. Uma resposta já obtida nunca é descartada só porque não
   conseguiu ser salva na memória depois.

## Cache de respostas repetidas

Perguntas **idênticas** (depois de normalizadas - sem diferenciar
maiúsculas, acentos ou pontuação) não disparam de novo toda a pesquisa
web + chamada à IA externa + auto-crítica. A resposta vem na hora, de um
cache local, sem nenhum custo de API.

Isso é diferente e complementar à memória vetorial: o cache é por
correspondência **exata** (rápido, grátis, mas só pega o literal); a
memória busca por **similaridade semântica** (entende parecido, mas
custa um embedding). A ordem de checagem no orquestrador é: cache →
memória → IA externa - sempre tentando o caminho mais barato primeiro.

```bash
# Ver quantas respostas estão em cache agora, e por quanto tempo valem
curl http://localhost:8000/cache/stats -H "X-API-Key: SEU_API_KEY"

# Forçar limpeza de entradas expiradas
curl -X POST http://localhost:8000/cache/clear -H "X-API-Key: SEU_API_KEY"

# Ajustar (ou desativar) o tempo de validade
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" -H "X-API-Key: SEU_API_KEY" \
  -d '{"key": "cache_ttl_minutos", "value": "120"}'
# "0" desativa o cache completamente
```

Uma chamada que falha (erro de rede, IA externa fora do ar) **nunca** é
guardada em cache - só respostas obtidas com sucesso. A limpeza de
entradas expiradas também acontece automaticamente a cada reinício do
servidor.

## Testes automatizados

A suíte cobre as camadas onde um bug silencioso seria mais caro:
licenciamento (criptografia), autenticação local, rate limit, e os gates
de aprovação/reversão de auto-modificação de código. Roda 100% offline -
nenhum teste depende de internet (nem da memória vetorial/ChromaDB, que
exige rede na primeira execução), pra continuar confiável mesmo em
ambientes restritos.

```bash
# Instala as dependências de teste (pytest, httpx) - não vão no instalador do app
pip install -r requirements-dev.txt

# Roda tudo
pytest

# Só um arquivo
pytest tests/test_self_modification.py

# Com mais detalhe
pytest -v
```

O que está coberto:

| Arquivo | O que testa |
|---|---|
| `test_licensing.py` | Licença válida, vitalícia, perto de expirar, expirada, assinatura inválida, payload adulterado, assinada por outra chave - usando um par de chaves gerado só para o teste, nunca a chave privada real |
| `test_auth_e_licenca.py` | 401 sem/com API key errada, 200 com a certa, 402 com licença inválida, `/health` e o painel sempre acessíveis |
| `test_rate_limit.py` | Limite por IP, contadores independentes por origem, bloqueio via API real, `/health` isento |
| `test_self_modification.py` | Sandbox de sintaxe, aprovação exige `approved_by`, só reverte a mudança mais recente, backup automático na aplicação E na reversão, bloqueio de path traversal/fora de `app/` |
| `test_database_concorrencia.py` | Modo WAL ativo, 20 escritas simultâneas sem erro, `busy_timeout` configurável |
| `test_conversation.py` | Contexto entre mensagens da mesma conversa, isolamento entre conversas diferentes, limite configurável, desativação |
| `test_i18n.py` | Normalização de locale, tradução de mensagens, comandos de configuração reconhecidos em português E inglês, prompts de sistema no idioma certo |
| `test_intent_router.py` | Classificação cacheada, chave inexistente/resposta inválida tratadas como pergunta segura, fallback nunca quebra, desativação |

Os testes de auto-modificação rodam contra um projeto **falso e
temporário** criado a cada teste - nunca tocam no código real do Zane.

## Concorrência

O Zane usa SQLite - leve, sem dependência externa, perfeito pro modelo
"uma instância por cliente" com uso pessoal/pequena equipe. Mas SQLite
não é um banco multi-writer de verdade: no modo padrão, escritas
simultâneas podem falhar com `database is locked`.

**O que já está mitigado:** toda conexão do Zane ativa **WAL** (Write-Ahead
Logging - leituras não bloqueiam escritas, e vice-versa) e um
**busy_timeout** de 5 segundos (configurável via
`ZANE_SQLITE_BUSY_TIMEOUT_MS`) - escritas concorrentes esperam a vez em
vez de falhar na hora. Testamos isso diretamente: 20 escritas disparadas
ao mesmo tempo, **zero erros**, todas persistidas (veja
`tests/test_database_concorrencia.py`).

**O que isso não resolve:** SQLite continua aceitando só **uma escrita por
vez**, mesmo com WAL - ele só faz a espera ser tolerante em vez de
imediatamente falhar. Para o perfil "uma pessoa, ou poucas, usando uma
instância" isso nunca chega a ser perceptível. Se o seu cliente for uma
**empresa com muitos usuários simultâneos na mesma instância** (não mais
"uma instância por cliente", mas "uma instância para todo mundo da
empresa"), picos de escrita concorrente mais sérios podem começar a gerar
lentidão (esperas, não erros) - nesse ponto, migrar para Postgres é o
próximo passo natural (exigiria trocar `app/database.py` para usar
`psycopg` em vez de `sqlite3` - não é uma mudança pequena, mas também não
afeta o resto da arquitetura).

## Memória de curto prazo (contexto de conversa)

Diferente da memória de longo prazo (busca por similaridade, entre
QUALQUER conversa já tida) e do cache (correspondência exata), esta
camada guarda as últimas mensagens de **uma conversa específica** -
permite perguntas de acompanhamento naturais, sem repetir o contexto
toda vez.

**Como funciona:** cada conversa é identificada por um `conversation_id`.
O painel web já gerencia isso automaticamente - gera um id na primeira
mensagem, reusa nas seguintes, e o botão "Nova conversa" limpa o
histórico e começa do zero.

Via API, é manual:
```bash
# 1a mensagem - sem conversation_id, o Zane gera um e devolve no campo "conversation_id"
curl -X POST http://localhost:8000/command -H "X-API-Key: SUA_CHAVE" \
  -H "Content-Type: application/json" -d '{"text": "qual a capital da França?"}'
# resposta inclui, por exemplo: "conversation_id": "a1b2c3d4e5f6..."

# 2a mensagem - reusa o mesmo conversation_id para manter o contexto
curl -X POST http://localhost:8000/command -H "X-API-Key: SUA_CHAVE" \
  -H "Content-Type: application/json" \
  -d '{"text": "e a população dela?", "conversation_id": "a1b2c3d4e5f6..."}'

# Limpar uma conversa específica
curl -X POST http://localhost:8000/conversation/clear -H "X-API-Key: SUA_CHAVE" \
  -H "Content-Type: application/json" -d '{"conversation_id": "a1b2c3d4e5f6..."}'
```

Ajustável via `memoria_curto_prazo_qtd_mensagens` (padrão 6 = últimas 3
trocas; `0` desativa). O histórico de cada conversa é podado
automaticamente (mantém só as últimas 200 mensagens por conversa) para
não crescer sem limite no banco.

## Internacionalização (i18n)

O Zane suporta português (pt-BR, padrão) e inglês (en) - na resposta que
ele gera, nos prompts de sistema enviados à IA externa (auto-crítica,
pesquisa web, IA externa), e no reconhecimento de comandos de
configuração ("configure X para Y" / "set X to Y").

**Trocar o idioma de resposta do Zane:**
```bash
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" -H "X-API-Key: SUA_CHAVE" \
  -d '{"key": "idioma", "value": "en"}'
```
Aceita variações comuns ("english", "inglês", "pt", "português" - tudo
normalizado para `pt-BR` ou `en`). Qualquer valor não reconhecido cai
para `pt-BR`. Some efeito imediatamente, sem reiniciar o servidor.

**Painel web:** tem seu próprio seletor de idioma (botão no topo, "PT-BR"/"EN")
- independente da configuração `idioma` do servidor, guardado só no
navegador. Isso permite, por exemplo, o painel estar em inglês para quem
está usando, enquanto o Zane responde em português (ou vice-versa).

**Adicionar um novo idioma:** edite `app/i18n.py` - acrescente o código
do locale em `LOCALES_SUPORTADOS`, preencha todas as chaves em
`MENSAGENS` para esse locale, e adicione os aliases relevantes em
`_ALIASES`. No painel web, replique o mesmo em `UI_STRINGS`
(`app/static/index.html`).

## Roteamento de intenção mais inteligente

As expressões regulares que reconhecem comandos de configuração
("configure X para Y" / "set X to Y") são rápidas e gratuitas, mas
exigem uma frase bem específica. Frases naturais como *"será que você
consegue trocar seu nome pra Jarvis?"* não batem com a regex.

**Como funciona:** quando a regex não reconhece nada, e antes de tratar
a mensagem como uma pergunta comum, o Zane faz uma chamada (barata,
**cacheada**) à IA externa pedindo para classificar a intenção: é um
pedido de alterar/consultar uma configuração, ou é mesmo uma pergunta?
A IA só pode apontar para uma chave de configuração que **realmente
existe** - se ela "inventar" uma chave ou não tiver certeza, o Zane trata
como pergunta comum (caminho seguro, sem risco de alterar algo errado).

Isso é puramente um **fallback**: comandos que já batem com a regex
("configure nome para Jarvis") continuam sendo resolvidos 100% de graça,
sem nenhuma chamada de IA - o custo extra só existe para os casos que a
regex sozinha não pegaria.

```bash
# Desativar (volta a usar só regex, sem custo extra de classificação)
curl -X POST http://localhost:8000/settings \
  -H "Content-Type: application/json" -H "X-API-Key: SUA_CHAVE" \
  -d '{"key": "roteamento_inteligente_ativo", "value": "false"}'
```
A classificação é cacheada com o mesmo TTL do cache de respostas
(`cache_ttl_minutos`) - perguntas repetidas não geram custo de
classificação de novo.

## O que falta plugar (próximas fases)

- Próximas camadas de auto-aprimoramento possíveis: consolidação automática
  de memórias parecidas, e (com mais cautela ainda) aplicar auto-modificações
  de código automaticamente para uma classe restrita de mudanças de baixo
  risco, sempre mantendo a aprovação humana como padrão.
- Voz (`app/voice.py`, Whisper) já funciona, mas fica de fora do
  instalador base do app desktop por padrão (ver "Comando de voz" abaixo)
  - instalável com um clique dentro do próprio app quando o cliente quiser.
- Assinatura de código dos instaladores Windows/macOS (hoje pendente -
  sem ela, SmartScreen/Gatekeeper avisam o cliente antes de abrir).

## Rodando o backend isoladamente (desenvolvimento)

Você não precisa do Electron pra mexer no backend - ele continua sendo um
FastAPI comum:

```bash
# 1. Criar ambiente virtual
python3 -m venv venv
source venv/bin/activate   # no Windows: venv\Scripts\activate

# 2. Instalar dependências
pip install -r requirements.txt
# (para trabalhar com comando de voz também: pip install -r requirements-voice.txt)

# 3. Configurar variáveis de ambiente
cp .env.example .env
# edite o .env e coloque sua ANTHROPIC_API_KEY

# 4. Rodar o servidor
uvicorn app.main:app --reload --port 8000
```

Para rodar o app desktop de verdade em cima disso (janela nativa + gestão
do processo Python), veja a seção "Instalação (app desktop)" acima.

## Testando

> Defina `API_KEY` no seu `.env` e inclua o header `X-API-Key` em toda
> chamada abaixo (exceto `/health` e `/license-status`). Sem licença
> válida configurada (`LICENSE_KEY`), a API responde `402` em tudo.

```bash
# Verifica se está de pé (não exige licença nem API key)
curl http://localhost:8000/health

# Manda um comando de configuração (resolvido localmente, sem IA externa)
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"text": "configure idioma para ingles"}'

# Manda uma pergunta que exige raciocínio (vai recorrer à IA externa)
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"text": "explique o que é fotossíntese em 2 frases"}'

# Avalia a última resposta (use o command_id retornado acima)
curl -X POST http://localhost:8000/feedback \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"command_id": 1, "rating": 1}'

# Vê as configurações atuais
curl http://localhost:8000/settings -H "X-API-Key: SEU_API_KEY"
```

## Estrutura do projeto

```
zane/
├── app/                     # backend Python - também o "seed" copiado pelo app desktop
│   ├── main.py              # servidor FastAPI (API HTTP, middlewares de licença/rate-limit)
│   ├── orchestrator.py      # decide local vs IA externa
│   ├── config.py            # configurações (editáveis por comando/voz)
│   ├── database.py          # SQLite - banco próprio do Zane
│   ├── memory.py            # memória de conhecimento (ChromaDB)
│   ├── external_ai.py       # chamada à IA externa (Claude), só quando necessário
│   ├── self_improvement.py  # feedback -> ajuste de confiança e esquecimento
│   ├── self_critique.py     # auto-crítica antes de entregar resposta externa
│   ├── strategy.py          # ajuste automático de estratégia geral
│   ├── self_modification.py # auto-modificação de código (aprovação humana obrigatória)
│   ├── licensing.py         # validação offline de licença (Ed25519)
│   ├── auth.py              # autenticação local via API key
│   ├── rate_limit.py        # limite de requisições por IP
│   ├── web_research.py      # pesquisa na web + síntese de múltiplas fontes
│   ├── response_cache.py    # cache de respostas exatas repetidas
│   ├── conversation.py      # memória de curto prazo (contexto de conversa)
│   ├── i18n.py              # internacionalização (pt-BR / en)
│   ├── intent_router.py     # roteamento de intenção (fallback via IA, cacheado)
│   ├── logging_config.py    # logging estruturado (observabilidade)
│   ├── static/index.html    # painel web (carregado dentro da janela do app desktop)
│   ├── voice.py              # STT via Whisper local + TTS via Web Speech API do navegador
│   └── models.py            # esquemas da API
├── desktop/                  # app desktop (Electron)
│   ├── main.js                # processo principal: sobe o backend, abre a janela
│   ├── preload.js              # ponte segura window.zaneDesktop.* pro painel
│   ├── backend-manager.js      # spawn/health-check/restart/kill do processo Python
│   ├── first-run-copy.js       # copia app/ pro diretório de dados do usuário (1x)
│   ├── backup-manager.js       # backup/restore nativo (zip)
│   ├── menu.js                 # menu nativo: backup, reiniciar backend, pasta de dados
│   ├── package.json            # config do electron-builder (instaladores win/mac/linux)
│   ├── build-scripts/          # baixa/valida/instala o Python portátil (não entra no pacote)
│   └── vendor/                 # Python portátil + dependências por plataforma (gitignored)
├── tests/                     # suíte pytest (licença, auth, rate limit, auto-modificação)
├── pytest.ini
├── requirements.txt
├── requirements-dev.txt       # + pytest, httpx (rodar a suíte de testes)
├── requirements-voice.txt     # + openai-whisper (instalado sob demanda no app desktop)
├── .env.example                # vira o .env inicial de cada instalação
└── README.md

zane_vendor_tools/           # NÃO distribuir ao cliente - fica só com o vendedor
├── generate_license.py      # gera novas licenças (usa a chave privada)
├── private_key.b64          # chave privada - guarde em local seguro
├── public_key.b64           # mesma chave já embutida em app/licensing.py
└── README.md
```

## Próximos passos sugeridos

1. Gerar os instaladores Windows/macOS via CI (GitHub Actions matrix) -
   nesta fase eles só foram construídos/testados para Linux localmente.
2. Assinar os instaladores Windows (certificado de code signing) e macOS
   (Developer ID + notarização), pra evitar avisos de SmartScreen/Gatekeeper.
3. Refinar a regra de decisão "local vs IA externa" em `orchestrator.py`
   (hoje é por padrão de frase + similaridade de memória; pode evoluir
   para o próprio Zane classificar a complexidade do pedido).
4. Decidir uma estratégia de merge/aviso para quando o instalador atualiza
   `app/` e o cliente já tem auto-modificações de código aprovadas
   localmente (hoje o app nunca sobrescreve automaticamente - ver
   "Auto-modificação de código" acima).

## Licença

Código aberto sob a [licença MIT](LICENSE). O sistema de licenciamento descrito acima continua no código como implementação de verificação offline com Ed25519, mas a `LICENSE_KEY` padrão do `.env.example` já libera o uso.
