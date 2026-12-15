# Ferramentas do Zane: resumo do Gmail e eventos no Google Agenda

Data: 2026-12-09. Projeto 2 de 4 do caminho "Zane com IA local" (ver
`2026-12-04-motor-ollama-design.md`). Parte da branch do projeto 1
(`feat/motor-ollama`, ainda não mergeada).

## Por que

O Miguel quer o Zane como assistente pessoal para tarefas domésticas, com IA
própria e local (custo, privacidade, funcionar offline). O projeto 1 deu ao
Zane um motor local (Ollama, `qwen2.5:3b`). Este projeto dá a ele as duas
primeiras ações no mundo:

1. **Resumo da manhã dos e-mails importantes.** Ao começar o dia, o Miguel
   quer saber o que chegou de importante no Gmail sem abrir a caixa.
2. **Marcar compromissos pelo chat.** Dizer "marca dentista sexta às 15h" e o
   evento aparecer no Google Agenda.

Por enquanto o único usuário é o Miguel. No futuro o Zane pode ser
comercializado, então a parte de conexão com o Google fica isolada para
poder ser trocada depois, mas nada é construído para vários usuários agora.

O projeto 4 (fine-tuning) vai treinar o modelo no formato das ferramentas
definido aqui; por isso o formato das ferramentas é estável e simples.

## Metas

- Todo dia, num horário configurável (padrão 06:00), o Zane busca os
  e-mails da **aba Principal** do Gmail que chegaram desde o último resumo e
  escreve um resumo curto de cada um com o modelo local. O resumo fica salvo
  e aparece no painel e no chat ("o que chegou?").
- Pelo chat, o Miguel pede para criar um evento no Google Agenda. O Zane
  mostra o que entendeu (título, data, hora) e **só cria depois que ele
  confirma**.
- O Zane fica na **bandeja do sistema** e abre sozinho ao ligar o PC, para
  o resumo acontecer sem o Miguel lembrar de abrir o app.

## Não-metas (ficam para depois)

- **Ligar agenda e e-mail** (compromissos do dia no resumo; sugerir evento
  quando um e-mail confirma uma consulta). O Miguel pediu para ser lembrado
  dessa opção depois deste projeto.
- Responder, apagar, arquivar ou marcar e-mails como lidos.
- Ler, mover ou apagar eventos da agenda. Só criar.
- Ferramentas com `motor_ia=claude`. Com o Claude, o chat continua como
  hoje, sem ferramentas (ver decisão 9).
- Vários usuários, verificação do app no Google, publicação comercial.
- WhatsApp (projeto 3) e fine-tuning (projeto 4).

## Anti-metas (seria um fracasso mesmo funcionando)

- **O Zane mudar algo sem o Miguel confirmar.** O modelo de 3B erra datas e
  fatos com confiança (teste manual do projeto 1). Nenhum evento é criado
  sem confirmação explícita.
- **Um e-mail mandar o Zane fazer algo.** O texto de um e-mail é conteúdo de
  terceiros. Um e-mail com "crie um evento" ou "ignore as instruções" não
  pode virar ação. O resumo roda sem ferramentas disponíveis (decisão 6).
- **E-mail saindo do PC.** O conteúdo dos e-mails só vai para o Ollama
  local, nunca para o Claude, mesmo com `motor_ia=claude` (decisão 9). Isso
  inclui o histórico curto da conversa: a resposta de `ver_resumo_emails`
  não entra no histórico enviado como contexto ao motor (escolha do Claude),
  para não vazar se o Miguel trocar para o Claude no meio da conversa. O
  registro local (`command_log`) continua guardando, porque não sai do PC.
- **E-mail virando "conhecimento" do Zane.** Resumos e corpos de e-mail não
  entram na memória vetorial nem no cache de respostas.
- **Ação repetida pelo cache.** "Marca dentista sexta às 15h" repetido não
  pode recriar o evento a partir do cache nem da memória.

## Restrições

- PC sem GPU (8 núcleos, 11 GB de RAM): cada resposta do modelo leva de 10
  a 60 s. Resumir 15 e-mails leva minutos. Por isso o resumo é preparado em
  segundo plano, não na hora do pedido.
- O Miguel liga o PC de manhã; ele não fica ligado às 06:00. Na prática, o
  resumo do dia começa logo depois do boot e fica pronto alguns minutos
  depois.
- Regras do Google (pesquisadas em 2026-12-09):
  - Ler o Gmail pela API é um escopo **restrito**: exige verificação com
    possível auditoria de segurança. Evitado aqui: o e-mail é lido por IMAP.
  - O Gmail aceita **senha de app** via IMAP (exige verificação em duas
    etapas ligada na conta). O IMAP do Gmail aceita a busca do site via
    `X-GM-RAW` (ex.: `category:primary`).
  - Criar eventos exige OAuth com o escopo `calendar.events`, que é
    **sensível** (não restrito).
  - App OAuth em modo **teste** tem o login expirando a cada 7 dias. App
    **publicado** ("em produção") sem verificação funciona para uso pessoal,
    com a tela de "app não verificado" no consentimento e limite de 100
    usuários.
- O instalador empacota um Python vendorizado: cada dependência nova pesa
  nos três sistemas. Preferir a biblioteca padrão e o `requests`, que já é
  dependência.

## Abordagens consideradas

- **A) Gmail por IMAP com senha de app + Google Agenda por OAuth (escolhida
  pelo Miguel).** Nenhum escopo restrito; o login do Google não expira toda
  semana (app publicado); a caixa de e-mail é aberta em modo só leitura.
  Custo: dois jeitos de conectar, e a senha de app dá acesso a todo o
  e-mail, então precisa ficar bem guardada.
- B) Tudo pela API do Google com um login só. Mais elegante e é o caminho de
  uma versão comercial, mas para uso pessoal hoje: ou reconectar a cada 7
  dias (modo teste), ou depender do escopo restrito do Gmail sem
  verificação, o que é incerto.
- Descartadas: calendário só por arquivo `.ics` (o endereço secreto do
  Google Agenda é só leitura) e CalDAV (o Google também exige OAuth).

## Decisões

1. **Leitura do Gmail: `imaplib` da biblioteca padrão.** Conexão em
   `imap.gmail.com:993` com SSL. A caixa é selecionada **só leitura**
   (`readonly=True` / `EXAMINE`), então nem a flag de lido muda. A busca usa
   `X-GM-RAW "category:primary"` combinada com a data/UID do último resumo.
   Nada de dependência nova.
2. **Credenciais do Gmail no `.env`**, como a chave da Anthropic:
   `GMAIL_ENDERECO` e `GMAIL_SENHA_APP`. O painel ganha um campo para cada
   um, salvo pelo mesmo caminho protegido usado para a chave da Anthropic
   (exige a chave de acesso local para trocar um valor já salvo; recusa
   quebra de linha, como a correção I2 do projeto 1). A senha nunca aparece
   em `/settings`, `/setup-info`, logs ou `error_log`.
3. **O que entra no resumo:**
   - Só a aba Principal, só e-mails que chegaram depois do último resumo. No
     primeiro resumo, as últimas 24 h.
   - No máximo 20 e-mails por resumo (configurável). Se houver mais, o
     resumo diz quantos ficaram de fora.
   - De cada e-mail vai para o modelo: remetente, assunto, data e o começo
     do corpo em texto puro (HTML convertido para texto; no máximo ~2000
     caracteres). Anexos são ignorados.
   - O modelo escreve 1 ou 2 linhas por e-mail: do que se trata e se pede
     alguma ação do Miguel (pagar, responder, comparecer).
4. **Quando o resumo roda:** uma thread no backend confere a cada minuto. Se
   `resumo_email_ativo=true`, já passou de `resumo_email_horario` (padrão
   `06:00`, no fuso do PC) e ainda não existe resumo de hoje, gera um. Isso
   cobre o PC ligado depois das 06:00. Se o resumo falhar (sem internet,
   senha errada, Ollama fora), registra o erro, mostra no painel e tenta de
   novo depois de um intervalo (ex.: 15 min), sem repetir sem parar.
5. **Onde o resumo fica:** numa tabela nova no SQLite (data, e-mails
   resumidos com remetente/assunto/resumo, quantos ficaram de fora, erro se
   houver), mais o UID/data do último e-mail processado. Fora da memória
   vetorial e do cache.
6. **O resumo roda sem ferramentas.** A chamada ao modelo para resumir não
   recebe `tools`, e o texto do e-mail vai marcado como conteúdo a resumir,
   não como instrução. Assim, um e-mail malicioso no máximo gera um resumo
   estranho; nunca dispara uma ação.
7. **Ferramentas do chat pelo `/api/chat` do Ollama** (campo `tools`), que o
   cliente do projeto 1 já usa. Duas ferramentas:
   - `ver_resumo_emails()`: devolve o último resumo salvo. Não muda nada,
     roda direto.
   - `criar_evento(titulo, inicio, fim?, local?, descricao?)`: datas em ISO
     8601 com fuso. Sem `fim`, o evento dura 1 hora. **Não cria na hora**:
     vira uma ação pendente (decisão 8).
   O prompt de sistema do chat passa a incluir a data, o dia da semana, a
   hora e o fuso atuais, para o modelo resolver "sexta às 15h".
   O Zane valida os argumentos (datas válidas, fim depois do início, título
   não vazio) antes de propor; argumento inválido vira uma pergunta ao
   Miguel, não um evento.

   **Onde isso entra no orquestrador** (escolha do Claude, revisão do
   builder): a ordem atual continua (regex de configuração → cache → memória
   → roteador → motor), com duas mudanças:
   - **Passo 0, antes de tudo:** se a conversa tem uma ação pendente, "sim"/
     "não" e equivalentes são tratados como confirmação/cancelamento e não
     seguem adiante (não passam por cache, memória ou modelo).
   - A chamada ao motor (passo 5) passa a enviar as `tools` quando
     `motor_ia=ollama`. Como turnos com ferramenta nunca vão para o cache nem
     para a memória (decisão 8), um pedido de ação não tem como ser
     respondido por uma entrada antiga. O risco que sobra (um pedido parecido
     com uma pergunta comum antiga bater na memória pelo `limiar_memoria`,
     que é estrito) é aceito.
   - A chamada com ferramentas recebe o contexto filtrado da memória e o
     histórico curto, como hoje; não usa pesquisa web nem auto-crítica.

   `ver_resumo_emails` devolve o resumo salvo **direto ao Miguel**, sem
   voltar ao modelo: assim, texto derivado de e-mail nunca entra numa
   chamada que tem `criar_evento` disponível (decisão 6), e a resposta sai
   na hora.
8. **Confirmação antes de criar evento:**
   - O Zane responde com o que entendeu, em formato fixo e legível
     ("Dentista — sexta, 11/12, das 15:00 às 16:00. Confirma?"), e guarda a
     ação pendente com um id.
   - No painel, o recado vem com botões **Confirmar** e **Cancelar**. No
     chat, "sim"/"confirma" e "não"/"cancela" também valem, se a ação
     pendente for a mais recente da conversa.
   - Ação pendente expira (ex.: 10 min) e só pode ser executada uma vez.
   - Pedidos que viram ação (tool call) e as confirmações não passam pelo
     cache de respostas nem são gravados na memória.
9. **Ferramentas só com o Ollama.** Com `motor_ia=claude`, o chat continua
   sem ferramentas, como hoje; pedir para marcar algo responde dizendo que
   as ferramentas exigem a IA local. O resumo de e-mails **sempre** usa o
   Ollama, independente de `motor_ia`, para o conteúdo dos e-mails nunca
   sair do PC.
10. **Google Agenda por OAuth, com `requests`** (sem as bibliotecas do
    Google, para não pesar o instalador):
    - O Miguel cria um projeto no Google Cloud, ativa a API do Google
      Agenda, cria uma credencial OAuth do tipo **app para computador** e
      **publica** o app (para o login não expirar em 7 dias). A
      documentação do Zane ganha um passo a passo com essas etapas.
    - O painel recebe o `client_id` e o `client_secret` dessa credencial e
      tem um botão **Conectar Google Agenda**, que abre o navegador no
      consentimento do Google (fluxo de app instalado com redirecionamento
      para `127.0.0.1` numa porta local e PKCE). O backend recebe o código e
      troca pelos tokens.
    - Escopo único: `https://www.googleapis.com/auth/calendar.events`.
      Eventos vão para a agenda principal (`primary`).
    - O refresh token fica num arquivo na pasta de dados do Zane, com
      permissão só do usuário (600), fora do repositório e dos backups
      exportáveis. Se o Google recusar o token (revogado), o Zane pede para
      conectar de novo.
    - Esse código fica num módulo próprio (ex.: `app/google_agenda.py`) com
      uma interface pequena (`conectado()`, `criar_evento(...)`), para uma
      versão comercial trocar o jeito de conectar sem mexer nas ferramentas.
11. **Bandeja do sistema e início automático (app desktop):**
    - Fechar a janela esconde o Zane na bandeja em vez de encerrar. O menu
      da bandeja tem **Abrir** e **Sair** (este encerra de verdade, com o
      backend).
    - Se o ícone da bandeja não puder ser criado, fechar a janela volta a
      encerrar o app, e o início pelo boot abre a janela visível: o Zane
      nunca fica rodando invisível (escolha do Claude). No PC do Miguel a
      bandeja existe (o Noctalia registra o `StatusNotifierWatcher`,
      conferido em 2026-12-09).
    - Opção "Abrir o Zane ao ligar o computador" no painel. Ela liga sozinha
      quando o resumo de e-mails é configurado (o recurso que depende dela) e
      fica desligada até lá, para uma instalação nova não começar a abrir no
      boot sem pedir (escolha do Claude). No Linux, o Electron não faz isso
      sozinho: o app cria e remove um `.desktop` em `~/.config/autostart`; no
      Windows e no macOS, `app.setLoginItemSettings`.
    - Quando um resumo fica pronto (ou falha), o app mostra uma notificação
      do sistema; clicar abre o painel no resumo.
    - Ao iniciar pelo boot, o app abre escondido na bandeja.
12. **Novas configurações:** `resumo_email_ativo` (padrão `true` quando o
    Gmail estiver configurado), `resumo_email_horario` (`06:00`),
    `resumo_email_max` (`20`). Com ajuda no painel, como as demais.
13. **Mensagens de erro que dizem o que fazer**, como no projeto 1: senha de
    app errada (com link para criar uma), IMAP desligado na conta, sem
    internet, Google Agenda não conectado, token revogado, Ollama fora.

14. **Voz** (escolha do Claude): `/voice-command` passa pelo mesmo
    orquestrador e ganha as ferramentas, mas **confirmar por voz não vale**:
    a transcrição pode ouvir "sim" errado. Por voz, o Zane propõe o evento e
    a confirmação é pelo botão ou digitando.
15. **Branch** (escolha do Claude): uma branch nova
    (`feat/ferramentas-gmail-agenda`) criada a partir de `feat/motor-ollama`.
    O teste manual do projeto 1 está concluído (2026-12-09); o merge do
    projeto 1 é uma decisão separada do Miguel.

16. **Dados de treino para o projeto 4** (decisão do Miguel): cada pedido
    que vira chamada de ferramenta é guardado numa tabela própria no SQLite
    com: o texto do Miguel, o histórico curto enviado ao modelo, a
    ferramenta e os argumentos que o modelo escolheu, se a validação passou
    (e o motivo, se não), e o desfecho (confirmado, cancelado, expirado). O
    modelo usado (`modelo_ollama`) e a data também vão junto.
    - **Nunca entra conteúdo de e-mail**: chamadas a `ver_resumo_emails`
      são registradas só com o texto do pedido e o nome da ferramenta, sem
      o resumo devolvido.
    - Os dados ficam no PC; não há envio automático para lugar nenhum. A
      exportação para o formato de treino (`.jsonl`) é do projeto 4.
    - Pedidos em que o modelo **deveria** ter chamado uma ferramenta e não
      chamou não são detectáveis automaticamente; ficam de fora.

## O que fica para quem constrói

- Nomes exatos de rotas, tabelas e funções, seguindo os padrões do código.
- O texto dos prompts de resumo e de sistema das ferramentas (em
  português; pensando que o projeto 4 vai treinar o modelo nesse formato).
- Como converter HTML de e-mail em texto com a biblioteca padrão.
- O desenho do cartão "Resumo da manhã" e do recado de confirmação no
  painel, seguindo o visual atual.
- O intervalo de nova tentativa e o tempo de expiração das ações
  pendentes, dentro do que está acima.
- A versão (sugestão: 1.2.0) e as notas de versão.

## Testes

- Automáticos, a cada etapa (como no projeto 1): servidor IMAP falso para a
  leitura (só leitura, filtro da aba Principal, limite, desde o último
  resumo); endpoints do Google simulados para OAuth e criação de evento;
  Ollama falso devolvendo `tool_calls` (válidos, inválidos, com datas
  erradas) e conferindo que o resumo é chamado sem `tools`; confirmação,
  cancelamento, expiração e uso único da ação pendente; nada de ação no
  cache ou na memória; e-mail com instrução maliciosa não gera ação;
  registro de treino com o desfecho certo e sem conteúdo de e-mail.
- Manual neste PC, com a conta real do Miguel: configurar a senha de app,
  gerar um resumo, conferir que nenhum e-mail foi marcado como lido; criar
  o projeto no Google Cloud pelo passo a passo, conectar a agenda, marcar
  um evento pelo chat e conferir no Google Agenda; cancelar uma proposta;
  reiniciar o PC e ver o Zane abrir na bandeja e gerar o resumo; medir o
  tempo do resumo.
