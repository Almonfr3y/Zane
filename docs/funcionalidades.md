# Funcionalidades do Zane

Detalhes de cada camada do Zane. Visão geral no [README](../README.md).

Os exemplos usam o backend rodando isolado em `localhost:8000` (veja [desenvolvimento](desenvolvimento.md)); no app desktop, a porta é escolhida automaticamente. Inclua `-H "X-API-Key: SUA_CHAVE"` em toda chamada, exceto `/health` e `/license-status`.

## Painel web

**Guia visual:** roxo é o Zane, rosa é a pessoa, o resto é preto. Há um só botão
rosa por tela, na ação principal; os outros ficam só com contorno. As cores são
variáveis no começo de `app/static/index.html`. A letra (Instrument Sans, licença
OFL) fica em `app/static/fontes/`, sem buscar nada na internet.

Depois de instalar, é só abrir o app Zane normalmente (ícone no
desktop/menu do sistema) - a própria janela do app já carrega o painel,
sem precisar abrir navegador nem colar nada: o app lê a chave de acesso
local e entra sozinho toda vez que abre. A partir daí:

- **Conversar** - chat com o Zane. Cada resposta mostra de onde veio
  (configuração, memória, IA externa), um indicador visual de confiança
  quando aplicável, e botões 👍/👎 para dar feedback (alimenta o ciclo de
  auto-aprimoramento automaticamente).
- **Configurações** - todas as configurações do Zane, editáveis ali
  mesmo, com uma explicação de uma linha para cada uma. Sem `curl`, sem
  editar arquivo.
- **Memória & pesquisa** - busca no que o Zane já sabe, e pesquisa na web
  com múltiplas fontes (se `SEARCH_API_KEY` estiver configurada).
- **Uso** - quantas chamadas à IA externa
  já foram feitas hoje (e o limite, se houver), e o histórico de mudanças
  de estratégia que o próprio Zane decidiu fazer.

No app desktop não há chave para digitar. Ao abrir o painel num navegador
comum, a chave ainda é pedida uma vez (campo `API_KEY` do `.env`) e fica
salva só ali.

O painel é um arquivo HTML único, sem dependências externas (nenhuma
fonte/CDN carregada da internet) - continua funcionando mesmo em rede
sem acesso externo.

## Sobre você

"Guarda que eu não como carne", "o que você sabe sobre mim?" e "esquece que eu
não como carne". Também dá para ver, incluir e apagar em **Memória & pesquisa**.

- Só entra o que a pessoa pede para guardar; nada é deduzido da conversa.
- Fica no banco local, vai para o modelo local junto da pergunta e não é enviado ao Claude.
- O pedido não fica no histórico, no log nem no registro de treino: "esquece" apaga de verdade.
- Um dado único novo (nome, telefone, endereço, aniversário) substitui o antigo.
- Senhas e códigos são recusados. "Esquece tudo sobre mim" pede confirmação.

## Motor de IA: Ollama (padrão), servidor local ou Claude

Quando a memória não sabe a resposta, o Zane pergunta a um **motor de IA**,
escolhido pela configuração `motor_ia`:

- `ollama` (padrão): um modelo que roda no seu PC, pelo [Ollama](https://ollama.com).
  Nada sai da máquina, não há custo por pergunta e funciona sem internet. O
  modelo vem da configuração `modelo_ollama` (padrão `qwen3:4b-instruct`; o
  `qwen2.5:3b` é mais leve). O endereço do Ollama vem de `OLLAMA_URL`
  (padrão `http://localhost:11434`).
- `openai_compativel`: um servidor local que fala o protocolo da OpenAI, como
  o LM Studio, o llama.cpp (`llama-server`) ou o Jan. O endereço vem da
  configuração `openai_url` (padrão `http://localhost:1234/v1`), o modelo de
  `openai_modelo` e, se o servidor pedir chave, de `OPENAI_COMPAT_API_KEY` no
  `.env`. Nada sai da máquina **quando o endereço é local** (`localhost`,
  `127.0.0.1`); se `openai_url` apontar para outro computador, as conversas
  vão para lá. A configuração `openai_ferramentas` guarda se o modelo aceita
  ferramentas (`sim` ou `nao`), preenchida pelo teste do servidor e zerada
  quando `openai_modelo` ou `openai_url` mudam.
- `claude`: a API da Anthropic. Exige `ANTHROPIC_API_KEY`, que pode ser salva
  pela aba Configurações do painel. Nesta versão os e-mails não vão para o
  Claude: quem usa o Claude como motor precisa do **Ollama** instalado para o
  resumo e o rascunho de e-mail.

Com `ollama` ou `openai_compativel`, o Zane **nunca** recorre ao Claude, nem quando o motor falha:
o usuário recebe uma mensagem dizendo o que fazer (abrir o Ollama, baixar o
modelo, tentar um modelo menor). Quem atualiza de uma versão anterior com a
chave da Anthropic já salva continua no Claude.

### Velocidade com o Ollama

- **Modelo sempre carregado:** cada chamada pede ao Ollama para manter o
  modelo na RAM por `ollama_manter_carregado_min` minutos (padrão 30; `-1` =
  sempre; `0` = padrão do Ollama, 5 min). Carregado, o `qwen3:4b-instruct` ocupa uns
  3,9 GB; descarregado, a próxima pergunta demora uns 35 s a mais.
- **Aquecimento:** quando o backend sobe (e quando `motor_ia` ou
  `modelo_ollama` mudam), o Zane carrega o modelo e já faz o Ollama ler o
  prompt de sistema e as ferramentas, em segundo plano.
- **Prefixo estável:** o prompt de sistema não muda de uma mensagem para
  outra (a data e a hora vão no começo da mensagem), então o Ollama
  reaproveita a leitura dele. O histórico da conversa vai como turnos de
  conversa, não colado no texto.
- **Streaming:** no chat por texto, a resposta aparece enquanto o modelo
  escreve (rota `POST /command/stream`, NDJSON: linhas
  `{"tipo": "pedaco", "texto"}` e, no fim, `{"tipo": "fim", "resultado"}`
  com o mesmo JSON de `/command`). Chamadas de ferramenta, atalhos, o Claude
  e a auto-crítica entregam só a resposta final.
- Para medir: `python scripts/benchmark_ia_local.py` (com o Ollama rodando;
  usa um banco temporário). O desempenho depende muito do PC: na bateria ou
  em modo economia, o mesmo modelo ficou 4× mais lento.

`motor_ia` só muda pelo painel ou por comando explícito ("configure motor_ia
para claude"). O roteamento inteligente não pode alterá-la, nem `openai_url`
ou `privacidade_claude_aceita`, para que um erro de interpretação nunca mande
suas conversas ou seus e-mails para fora do PC. `privacidade_claude_aceita`
também não muda por comando no chat.

```bash
# Estado do Ollama, do modelo e do download
curl http://localhost:8000/ollama/status -H "X-API-Key: SUA_CHAVE"

# Baixar o modelo configurado (em segundo plano; acompanhe pelo status)
curl -X POST http://localhost:8000/ollama/baixar-modelo -H "X-API-Key: SUA_CHAVE"

# Modelos que o motor oferece (sem "motor", usa o atual; vazio se o servidor não responder)
curl "http://localhost:8000/motor/modelos?motor=openai_compativel" -H "X-API-Key: SUA_CHAVE"

# Testar o servidor compatível com OpenAI configurado: conexão, modelos e suporte a ferramentas
curl -X POST http://localhost:8000/motor/testar -H "X-API-Key: SUA_CHAVE"
# {"conectou": true, "ferramentas": "sim", "modelos": ["..."]}

# Estado da primeira abertura (sem autenticação): motor escolhido e se está pronto
curl http://localhost:8000/setup-info
```

```json
{"motor_ia": "ollama", "motor_pronto": true, "primeiro_start": false,
 "ollama": {"rodando": true, "modelo": "qwen3:4b-instruct", "modelo_baixado": true, "versao": "0.5.0",
            "download": {"ativo": false, "baixado": 0, "total": 0, "erro": null}},
 "anthropic_configurada": false, "api_key_gerada": null}
```

## Lembretes e tarefas

Guardados na tabela `lembretes` do banco local; não precisam de conta nem de
internet. O código entende os pedidos (`app/lembrete_texto.py` e
`app/lembretes.py`), sem passar pelo modelo, em qualquer motor de IA. Não há
confirmação: a resposta sempre diz a data entendida, e dá para apagar.

| Para | Exemplos |
|---|---|
| Criar | "me lembra de pagar a luz sexta às 10h", "me lembra daqui a 20 minutos de tirar o bolo", "nova tarefa: revisar o TCC" |
| Repetir | "todo dia às 8h", "de segunda a sexta às 7h", "toda terça e quinta às 18h", "todo dia 5" |
| Ver | "meus lembretes", "o que falta fazer hoje?" |
| Concluir | "já paguei a luz", "marca estudar como feito" |
| Mudar | "adia o lembrete da luz para amanhã às 10h", "muda o lembrete do futebol para as 19h" |
| Apagar | "apaga o lembrete da luz" |

- **Dia sem hora:** avisa às 9h. **Sem dia nem hora:** fica na lista, sem aviso, e a resposta diz isso.
- **Aviso:** o app desktop confere a cada 15 s. O que venceu com o PC desligado avisa quando o Zane abrir; uma rotina perdida várias vezes avisa uma vez só.
- **Painel:** o cartão "Resumo da manhã" lista tudo, com concluir, apagar e, nos atrasados, adiar 1 hora. As tarefas do dia aparecem também junto da agenda ("o que tenho amanhã?") e do resumo.
- **De tanto em tanto tempo:** "de 8 em 8 horas a partir das 22h", "de 2 em 2 horas das 8h às 20h", "a cada 3 dias". O menor intervalo é de 10 minutos. Concluir atrasado não empurra os próximos.
- **Antes de um compromisso:** "me avisa 30 minutos antes do dentista", "me lembra de levar os exames na véspera da consulta" (`app/lembrete_antes.py`). O Zane confere o compromisso a cada 5 minutos: se ele mudar de horário, o lembrete muda junto; se for cancelado, o lembrete fica e diz isso. Se você adiar o lembrete, ele deixa de acompanhar. Se não achar o evento, ou achar mais de um, não guarda nada e diz por quê.
- **Alarme e timer:** "me acorda às 6h30", "põe um timer de 10 minutos". São lembretes comuns: aparecem como notificação, sem tocar sem parar.
- **Ainda não faz:** "a cada 3 meses", "uma vez por semana" (ele diz que não sabe e não guarda nada) e avisos no celular.

## Resumo da manhã e ferramentas (Gmail e Google Agenda)

Só funcionam depois de conectar as contas: veja o passo a passo em
[google-agenda.md](google-agenda.md). Tudo se configura no painel, em
Configurações → Conexões.

**Resumo da manhã.** Uma thread do backend confere a cada minuto. Se
`resumo_email_ativo` for `true`, já passou de `resumo_email_horario` (padrão
`06:00`, hora local) e ainda não há resumo de hoje, ele gera um; por isso,
um PC ligado depois das 06:00 gera o resumo logo ao abrir o Zane. O Zane lê
o Gmail por IMAP (`imap.gmail.com:993`, SSL) com uma senha de app, abre a
caixa **só para leitura** e busca só a **aba Principal**, desde o último
resumo (no primeiro, as últimas 24 h). Entram no máximo `resumo_email_max`
e-mails (padrão 20; os que passarem disso são contados como "ficaram de
fora"), e de cada um vão ao modelo o remetente, o assunto, a data e os
primeiros 2000 caracteres do corpo em texto. O modelo escreve 1 ou 2 linhas
por e-mail. Se falhar (sem internet, senha errada, Ollama fechado), o painel
mostra o motivo e o Zane tenta de novo em 15 minutos. O resumo fica no
cartão "Resumo da manhã" do painel (com o botão "Gerar agora") e responde a
perguntas como "o que chegou?" no chat.

```bash
# Último resumo salvo
curl http://localhost:8000/resumo-email/ultimo -H "X-API-Key: SUA_CHAVE"

# Gerar agora (em segundo plano)
curl -X POST http://localhost:8000/resumo-email/gerar -H "X-API-Key: SUA_CHAVE"
```

**Ferramentas do chat.** Com qualquer motor que as suporte (Ollama, servidor
compatível com OpenAI cujo modelo aceite ferramentas, ou Claude), o modelo
pode chamar quatro ferramentas: `ver_resumo_emails` (devolve o último resumo direto a você),
`criar_evento` (título, início, fim opcional, local e descrição),
`desmarcar_evento` (nome do evento) e
`escrever_email` (prepara o rascunho de um e-mail novo). Com a pesquisa web ligada (`pesquisa_web_ativa`), as ferramentas ficam
desligadas: o resumo e a agenda pelo chat só funcionam com ela desligada. Se o
modelo do Ollama escolhido não aceitar ferramentas (o Ollama responde "does not
support tools"), o chat segue normalmente, mas as ferramentas ficam
indisponíveis; troque por um modelo com suporte (por exemplo `qwen3:4b-instruct`). O
prompt do chat inclui a data, a hora e o fuso atuais, para o modelo entender
"sexta às 15h".

**Confirmação.** `criar_evento` **nunca cria na hora**: o Zane responde com o
que entendeu ("Dentista — sexta, 11/12, das 15:00 às 16:00. Confirma?") e
guarda uma ação pendente. No painel, aparecem os botões **Confirmar** e
**Cancelar**; no chat, "sim" ou "não" também valem. A ação expira em 10
minutos e só roda uma vez. Datas inválidas ou fim antes do início viram uma
pergunta, não um evento. **Por voz, confirmar não vale** (a transcrição pode
ouvir "sim" errado): o Zane propõe e você confirma pelo botão ou digitando.
Se você não falar do fim nem da duração, o evento dura 1 hora e vai para a agenda principal.

```bash
curl -X POST http://localhost:8000/acoes/ID/confirmar -H "X-API-Key: SUA_CHAVE"
curl -X POST http://localhost:8000/acoes/ID/cancelar  -H "X-API-Key: SUA_CHAVE"
```

**Convites direto na agenda.** Com `convites_automaticos` em `true` (o padrão é
`false`, e só muda em Configurações), o Zane confere os e-mails novos a cada
`convites_intervalo_min` minutos (padrão 15) e põe na sua agenda, **sem pedir
confirmação**, as reuniões para que você foi convidado. Valem os e-mails que
chegarem depois de ligar, com o Zane aberto.

- **Convite formal** (anexo `.ics` do Google, Outlook ou Teams): lido por
  código, sem o modelo. Se já está na agenda, ou se você o apagou, o Zane não
  mexe. Se quem convidou remarca ou cancela, ele muda ou apaga só o evento que
  ele mesmo criou.
- **Convite no texto:** só da aba Principal, de remetente confirmado pelo Gmail
  e fora de listas de e-mail. O dia e a hora são lidos por código, contados da
  data do e-mail; o modelo só diz se é um convite e sugere o título. Se o dia
  ou a hora não está claro, o Zane não adiciona e explica o motivo.

O cartão do painel mostra os convites recentes, com o botão **Desfazer**, e o
app avisa na área de trabalho. O Zane nunca responde ao e-mail nem confirma
presença, e adiciona no máximo 10 eventos por dia. O texto do e-mail não é
guardado.

**Aviso antes do compromisso.** O app avisa na área de trabalho
`aviso_compromisso_min` minutos antes (padrão 10; 0 desliga), com o que mais
estiver marcado no mesmo horário. A agenda é relida a cada 5 minutos e, perto da
hora, a cada minuto; sem internet, vale a última leitura. Os títulos ficam só na
memória do programa. Precisa do Zane aberto ou na bandeja.

**Do jeito que se fala.** Sem passar pelo modelo: "como tá meu dia amanhã?",
"quanto falta pro dentista?", "o dentista foi cancelado", "não vou mais na
academia", "o dentista agora é às 16h", "empurra a reunião meia hora". Contar uma
mudança só vale se o evento está na agenda, e sempre com confirmação.

**Conflito de horário.** Ao marcar ou remarcar, a proposta diz o que você já tem
nesse horário; numa série, só a primeira vez é conferida. "O que tenho amanhã?"
também aponta compromissos sobrepostos.

**Agenda no resumo e no chat.** Com o Google Agenda conectado, o cartão "Resumo
da manhã" mostra os compromissos de hoje, mesmo sem o Gmail. Eles são lidos da
agenda principal na hora (ao abrir, ao voltar para a janela, a cada 10 minutos e
depois de marcar ou desmarcar), não ficam guardados com o resumo. No chat:

- "o que tenho amanhã?", "minha agenda da semana que vem", "tô livre sexta?"
  mostram os dias pedidos; "mostra minha agenda" mostra os próximos 7 dias;
- "quando é o dentista?" procura pelo nome nos próximos 12 meses;
- "me mostra o resumo da manhã" traz a agenda de hoje e os e-mails.

Essas perguntas são reconhecidas e respondidas por código: o modelo local não
participa, porque inventaria horários. A agenda mostrada fica fora do histórico
enviado ao motor. Pela API: `GET /agenda/hoje`.

**Dia e nome do evento.** O modelo local erra o dia da semana e às vezes troca o
nome, então o código confere com o que você escreveu ("sexta", "dia 20 de
janeiro", "daqui a 3 dias") e corrige. Observação ou local que você não disse são
descartados. Um dia da semana é sempre o próximo; para hoje, diga "hoje".

**Eventos que se repetem.** "Academia toda segunda e quarta às 7h", "remédio todo
dia às 8h", "aluguel todo dia 5", "terapia sexta às 15h a cada 15 dias", "aula toda
terça por 8 semanas" ou "até 30/06": a repetição também é lida por código e
aparece na confirmação ("toda segunda e quarta"). O modelo só diz o nome e a hora.
Com "todas" ("desmarca todas as academias"), o Zane apaga a série inteira, depois
de avisar e pedir confirmação; sem isso, só o dia pedido. Remarcar muda um dia só.

**Remarcar evento.** "Passa o dentista de amanhã para sexta às 15h", "adia a
reunião em 1 hora", "a reunião com o João mudou para segunda": o Zane acha o
evento, mostra como está e como fica, avisa se já há outro compromisso no
horário novo e **só muda depois da confirmação** (**Confirmar** ou "sim"). Sem
hora nova, fica a mesma hora; sem dia novo, o mesmo dia; a duração não muda, a
não ser que você diga ("das 14h às 16h"). "Às 3h" é entendido como 15h. Num
evento que se repete, muda só aquele dia. Local, convidados e observações ficam
como estão, e os convidados **não** são avisados. É tudo por código, com motor
local; com o Claude como motor, esse pedido ainda não é reconhecido.

**Desmarcar evento.** "Desmarca o dentista de amanhã": o Zane procura na agenda
principal (próximos 12 meses) pelo nome, dia e hora do pedido, mostra o evento
que achou e **só apaga depois da confirmação** (**Apagar evento** ou "sim"). A
busca é feita por código, não pelo modelo. Se mais de um evento servir, ou se o
dia não bater, ele lista as opções e não escolhe. Num evento que se repete, só
aquela data é apagada.

**Aviso de "não fiz nada".** Se o modelo disser que marcou, desmarcou ou enviou
algo sem ter usado uma ferramenta, o Zane acrescenta um aviso de que nada foi
alterado, e a resposta não pode virar memória.

**Enviar e-mail.** Peça com o endereço completo: "escreve para
ana@exemplo.com avisando que vou atrasar". O modelo local escreve o rascunho
numa segunda chamada, e o painel mostra destinatário, assunto e texto, com
**Enviar**, **Editar** e **Cancelar**. Regras:

- Só sai pelo botão **Enviar**; "sim" digitado ou falado não envia.
- O endereço precisa ter sido digitado por você na conversa. Se faltar, o Zane
  pergunta. É um destinatário por e-mail, sem anexos.
- O rascunho vale 1 hora. O texto é apagado do banco quando ele é enviado,
  cancelado, substituído ou expira, e nunca vai para o registro de treino.
- Se o Gmail recusar ou não houver internet, o texto continua no cartão para
  tentar de novo. Se a conexão cair no meio do envio, o Zane não reenvia: pede
  para você conferir a pasta Enviados.
- O pedido precisa dizer o assunto; sem isso, o Zane pergunta em vez de inventar.
- "Envie este texto para bia@exemplo.com" manda palavra por palavra a última
  resposta ou o último rascunho da conversa, ou o texto colado no pedido (entre
  aspas, depois de ":" ou nas linhas de baixo). O último rascunho fica até 1 hora
  só na memória do programa, nunca no disco.
- "Explicando quem você é" faz o Zane escrever como Zane, com fatos fixos sobre
  ele. Nos outros e-mails, quem assina é você: diga "configure nome_usuario para
  Seu Nome" (também aparece como remetente).
- Se sobrar um campo como "[Seu cargo]", o modelo reescreve uma vez; se ainda
  sobrar, o envio fica bloqueado até você editar.
- Confira o texto: o modelo é pequeno e às vezes acrescenta algo que você não
  disse.

Pela API, `POST /acoes/ID/confirmar` aceita `{"para", "assunto", "corpo"}` com
o texto editado.

**Conexão com o Google.** O login usa OAuth de app instalado (com PKCE), com
o redirecionamento para o próprio backend em `127.0.0.1`, e pede um único
escopo, `calendar.events`. O token de acesso fica num arquivo (`google_token.json`)
na pasta de dados do Zane, só com permissão do seu usuário, fora dos backups
exportáveis. `GMAIL_SENHA_APP`, `GOOGLE_CLIENT_SECRET` e os tokens nunca
aparecem em `/settings`, `/setup-info`, respostas da API nem logs.

**O que o Zane nunca faz:**

- Responder, apagar, arquivar ou marcar e-mails como lidos.
- Criar ou apagar um evento, ou enviar um e-mail, sem confirmação (e nunca por voz).
- Mandar o conteúdo dos seus e-mails para o Claude sem o aceite de privacidade
  (`privacidade_claude_aceita`, que ainda não tem tela nesta versão). Sem ele,
  o resumo e o rascunho de e-mail usam o motor local (com `motor_ia = claude`,
  o Ollama), e são sempre gerados
  sem ferramentas, então uma instrução escondida num e-mail não vira ação.
- Guardar e-mail na memória vetorial, no cache de respostas ou no histórico
  enviado ao motor. Turnos com ferramenta e confirmações também não vão para
  o cache nem para a memória.

**Bandeja e início automático (app desktop).** Fechar a janela esconde o Zane
na bandeja; "Sair" no menu da bandeja encerra de verdade. Se a bandeja não
puder ser criada, fechar a janela encerra o app. A opção "Abrir o Zane ao
ligar o computador" (Configurações → Conexões) liga sozinha quando você
configura o Gmail; ao iniciar pelo boot, o app abre escondido na bandeja.
Quando um resumo fica pronto (ou falha), o app mostra uma notificação do
sistema; clicar abre o painel.

### Início automático no Hyprland e no Sway

A opção cria `~/.config/autostart/zane.desktop`. GNOME, KDE e outros ambientes
leem essa pasta no login, mas o Hyprland e o Sway, iniciados sem o `uwsm` ou
outro gerenciador de sessão, não. Se o Zane não abrir sozinho, ponha o comando
na configuração do compositor, com o caminho de onde o app está:

```
# ~/.config/hypr/hyprland.conf
exec-once = /caminho/para/Zane-1.3.0.AppImage --hidden

# ~/.config/sway/config
exec /caminho/para/Zane-1.3.0.AppImage --hidden
```

Com o `.deb`, o comando é `/opt/Zane/zane-desktop --hidden`. O `--hidden` faz o
Zane abrir na bandeja, sem mostrar a janela. Nesse caso, a opção do painel não
controla mais o início automático: para desligar, apague a linha.

### Caixa rápida

Uma caixa de texto por cima do que você está fazendo, para perguntar ou marcar
algo sem abrir o Zane inteiro. Faz o mesmo que o chat, com os mesmos cartões de
confirmação. Esc ou o atalho escondem; se fechar enquanto ele pensa, a resposta
estará lá ao reabrir. Depois de 10 minutos parada, começa outra conversa. "Abrir
no Zane" leva a conversa para a janela completa. Precisa do Zane aberto ou na
bandeja; senão, o atalho o inicia.

O atalho é do seu sistema: ligue uma tecla a `Zane.AppImage --caixa`. No Linux,
com o `socat`, dá para avisar direto o Zane aberto, sem iniciar outro processo:

```bash
printf alternar | socat -t 1 - UNIX-CONNECT:$XDG_RUNTIME_DIR/zane-caixa.sock || Zane.AppImage --caixa
```

No Hyprland, em `hyprland.lua` (a janela é transparente e de tamanho fixo; só o
cartão dentro dela cresce):

```lua
hl.window_rule({
    name = "zane-caixa", match = { title = "^Zane: caixa rápida$" },
    float = true, pin = true, move = "monitor_w*0.5-340 monitor_h*0.16",
    border_size = 0, rounding = 0, no_shadow = true, no_blur = true,
})
```

## Ações no computador (Linux)

Pelo chat ou pela caixa rápida, o Zane também mexe no computador quando você pede:

| Você pede | O que acontece |
|---|---|
| "abre o Firefox" | abre o aplicativo, que continua aberto se o Zane fechar |
| "me mostra minhas fotos" | abre a pasta no gerenciador de arquivos |
| "acha o contrato do aluguel" | mostra até 5 arquivos, pelo nome |
| "move o boleto.pdf para Documentos", "move o 1 para Documentos" | move na hora, com **Desfazer** |
| "cria a pasta Casa", "cria a pasta Casa e move o boleto para lá" | cria na hora, com **Desfazer** |
| "instala o GIMP" | mostra um cartão com origem, versão e tamanho; só instala no botão **Instalar** (ou "sim" digitado) |

Se houver mais de um resultado, ele mostra uma lista: responda "o 2". Dizer
"desfaz" desfaz a última mudança daquela conversa.

**Limites.** Só mexe na sua pasta pessoal, fora das pastas ocultas. Move um arquivo
por vez e nunca substitui outro com o mesmo nome. Não apaga, não renomeia, não
abre arquivos e não busca pelo conteúdo. "Desfazer" não mexe se o arquivo mudou
depois. Pastas novas ficam em Documentos, a menos que você diga o lugar.

**Instalar.** Procura no repositório oficial (`pacman`) e depois no Flathub, se ele
estiver configurado. Nunca usa o AUR. A lista de pacotes não é atualizada pelo Zane:
se ela estiver antiga, ele pede para você atualizar o sistema.

Quem escolhe a ação é o modelo, então o tempo de resposta e os acertos dependem
dele. Para desligar tudo, coloque `acoes_pc_ativas` em `false`, em Configurações.

```bash
# Desfazer um movimento (o número vem no campo "desfazer" da resposta)
curl -X POST http://localhost:8000/pc/movimentos/1/desfazer -H "X-API-Key: SUA_CHAVE"

# Instalação em andamento: "nenhuma", "instalando", "pronto" ou "falhou"
curl http://localhost:8000/pc/instalacao -H "X-API-Key: SUA_CHAVE"
```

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

- **Respostas do modelo local (Ollama) só são guardadas com 👍.** Sem
  avaliação, elas não vão para a memória nem para o cache (um modelo pequeno
  erra fatos com confiança, e um erro guardado voltaria como "lembrança").
  O 👍 guarda pergunta e resposta, **se a pergunta se sustenta sozinha**: não
  guarda quando a pergunta depende da anterior (começa com "e …" ou tem
  palavras como "ele", "isso", "aquele", "lá", "também", "o mesmo") nem
  quando depende do momento ("hoje", "agora", "amanhã"…). Uma continuação
  sem essas palavras ("qual a população?") ainda pode ser guardada: nesse
  caso, não dê 👍, ou use o 👎 para apagar. Uma
  aprovação nova da mesma pergunta substitui a anterior. O 👎 tira a
  resposta da memória e do cache na hora, inclusive quando ela veio de lá.
  Vale o último clique: dá para trocar 👍 por 👎 no painel.
- Respostas do Claude continuam indo para a memória e o cache na hora.
- Se a resposta veio da **memória** (`source: memory_hit`), a memória usada
  ganha ou perde confiança. Memórias com **3 feedbacks negativos** seguidos
  são **esquecidas automaticamente** (removidas da base) — o Zane
  "desaprende" o que estava errado, sem você precisar editar nada à mão.
- O **limiar de similaridade** (`limiar_memoria`, padrão 0.2, entre 0.10 e
  0.30) é recalculado a partir das últimas avaliações: muitos negativos → o Zane fica mais exigente para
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

Por padrão (`auto`), a auto-crítica só roda com o Claude. Com o Ollama ela
fica desligada: num PC sem GPU, cada chamada extra ao modelo local custa de
20 a 60 s, e um modelo de 3B pouco melhora a própria resposta. Use `true`
para forçar (ex.: Ollama numa máquina com GPU) ou `false` para desligar
sempre, quando quiser velocidade em vez de rigor:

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
  Só entram memórias com distância abaixo de `limiar_contexto_memoria`
  (padrão 0.4): as sem relação com a pergunta ficam de fora, porque um
  modelo local pequeno tende a responder ao contexto em vez da pergunta.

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
   # Pedir para o Claude redigir a mudança (exige motor_ia = claude; com o
   # Ollama, responde 409: um modelo local pequeno gera código ruim)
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

Vale só para o Claude (`motor_ia = claude`): o Ollama e o servidor local
compatível com OpenAI rodam no PC e não têm
custo por chamada, então suas respostas não contam no limite nem em `/usage`.
Como cada pessoa usa a própria chave da Anthropic, um bug, um loop ou o uso
indevido por alguém na mesma rede poderia disparar a conta sem controle. O
limite diário evita isso.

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

**Como funciona:** quando a regex não reconhece nada e nem o cache nem a
memória têm a resposta, o Zane faz uma chamada (**cacheada**) ao motor de IA
pedindo para classificar a intenção: é um
pedido de alterar/consultar uma configuração, ou é mesmo uma pergunta?
A IA só pode apontar para uma chave de configuração que **realmente
existe** - se ela "inventar" uma chave ou não tiver certeza, o Zane trata
como pergunta comum (caminho seguro, sem risco de alterar algo errado).

Por padrão (`auto`), o roteador só roda com o Claude, pelo mesmo motivo
da auto-crítica (o custo de uma chamada extra ao modelo local sem GPU). Com
o Ollama, os comandos de configuração precisam seguir a forma da regex
("configure nome para Jarvis"). Use `true` para forçar.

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

## Como a memória compara perguntas

A memória vetorial (ChromaDB) indexa a **pergunta** que gerou cada resposta,
e não a resposta em si: uma pergunta nova é comparada com perguntas antigas,
textos da mesma natureza. Os embeddings vêm de um modelo multilíngue
(`paraphrase-multilingual-MiniLM-L12-v2`, ONNX via fastembed), que entende
português, e a comparação usa distância de cosseno.

Na prática, com o limiar padrão de 0.2: "em que cidade fica a UVV?" é
respondida pela memória guardada para "onde fica a UVV?" (distância 0.15),
mas "onde fica a USP?" e "qual a capital da Alemanha?" vão para a IA externa.

Instalações que vieram da versão anterior (modelo só em inglês, indexando
a resposta) têm a memória migrada automaticamente no primeiro uso: cada
memória é reindexada pela pergunta registrada nos metadados, a coleção
antiga é mantida intacta e o limiar volta ao padrão uma única vez, porque a
escala de distância mudou.

## Resiliência sem internet

O modelo de embeddings (~240 MB) é baixado **uma única vez, em segundo plano,
quando o Zane abre pela primeira vez**. O painel mostra o progresso, e o chat
funciona normalmente enquanto isso, só que sem a memória. O que deveria ser
guardado nesse período (um 👍, por exemplo) fica pendente e entra na memória
quando o download termina. Sem internet, o Zane tenta de novo a cada 2 minutos
e continua de onde parou, mesmo depois de fechado. Cada arquivo é conferido
com um SHA-256 fixo no código (`app/modelo_memoria.py`).

**Degradação elegante:** se a memória vetorial falhar por esse ou qualquer
outro motivo, o orquestrador (`app/orchestrator.py`) não quebra: segue sem
memória, registra o erro no log e em `/diagnostics`, e ainda entrega a
resposta da IA externa normalmente. Uma resposta já obtida nunca é
descartada só porque não pôde ser salva na memória.

**Possível melhoria:** embutir o modelo no instalador, para que nem o
primeiro uso dependa de rede (ao custo de ~240 MB a mais no download).

## Observabilidade

Três camadas para diagnosticar problemas de uma instância sem precisar
depurar o código.

**1. Logs estruturados em arquivo** (`ZaneBackend/data/logs/zane.log`,
formato JSON, um por linha, com rotação automática em 5MB - acessível pelo
menu "Zane" → "Abrir pasta de dados"):
```bash
tail -f ZaneBackend/data/logs/zane.log | jq   # arquivo, filtrável com jq
```
Erros do próprio processo Electron (ex: backend que não subiu) ficam em
`ZaneBackend/data/logs/electron-backend.log`, no mesmo diretório.

**2. Captura de erros não tratados** - qualquer exceção inesperada é
registrada (no log e no banco) com stack trace completo, e quem está usando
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

## Concorrência

O Zane usa SQLite - leve, sem dependência externa, perfeito pro modelo
"uma instância por pessoa" com uso pessoal ou de uma equipe pequena. Mas SQLite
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
instância" isso nunca chega a ser perceptível. Se a instância passar a
atender **uma empresa com muitos usuários simultâneos** (não mais
"uma instância por pessoa", mas "uma instância para todo mundo da
empresa"), picos de escrita concorrente mais sérios podem começar a gerar
lentidão (esperas, não erros) - nesse ponto, migrar para Postgres é o
próximo passo natural (exigiria trocar `app/database.py` para usar
`psycopg` em vez de `sqlite3` - não é uma mudança pequena, mas também não
afeta o resto da arquitetura).
