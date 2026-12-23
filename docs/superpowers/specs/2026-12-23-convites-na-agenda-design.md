# Convites de reunião por e-mail direto na agenda

Data: 2026-12-23. Situação: aprovado pelo Miguel em 2026-12-23.

## Intenção

Quando chega um e-mail convidando o Miguel para uma reunião, o Zane coloca a
reunião na agenda do Google sozinho, sem pedir validação.

Hoje o Zane lê os e-mails novos uma vez por dia, só para resumir, e criar um
evento sempre passa por uma confirmação no chat.

## Decisões do Miguel

- Adicionar sem pedir validação.
- Caminho 2: convites formais e convites escritos no texto, estes só quando a
  data e a hora estão claras.

## Abordagens consideradas

1. **Só convites formais (`.ics`).** A mais confiável, mas ignora os convites
   escritos no texto.
2. **Formais e texto claro (escolhida).** No texto, o modelo só diz se é um
   convite; a data e a hora são lidas por código.
3. **Tudo o que o modelo achar que é reunião.** Pega mais convites, mas o modelo
   local erra datas, e propaganda e golpes entrariam na agenda.

## Como funciona

A cada 15 minutos, com o Zane aberto, a opção ligada, e o Gmail e a Agenda
conectados, o agendador lê os e-mails que chegaram desde a última checagem. A
leitura continua sem alterar nada na caixa e tem um marcador próprio, separado
do resumo da manhã. Ao ligar a opção, valem só os e-mails dali em diante.

### Convite formal (anexo `.ics`, sem usar o modelo)

- Vale para qualquer aba do Gmail, menos Promoções, Social e Spam.
- Título, início, fim, fuso, local, link e repetição vêm do anexo.
- Se a agenda já tem um evento com o mesmo identificador (o Google muitas vezes
  adiciona sozinho), o Zane não faz nada.
- Remarcação ou cancelamento: muda ou apaga o evento **só se foi o Zane que o
  criou**, e avisa.

### Convite no texto

Só e-mails da aba Principal, e só se passarem por tudo, nesta ordem:

1. Não é lista de e-mails nem propaganda (cabeçalho `List-Unsubscribe`), e o
   Gmail confirmou o remetente (`Authentication-Results`).
2. O código acha **um só dia e um só horário** (ou um intervalo, "das 15h às
   16h") no texto novo, sem as respostas anteriores citadas. "Amanhã" e "quinta"
   contam a partir da data do e-mail, não de quando o Zane leu.
3. O horário é futuro e está a no máximo 730 dias.
4. O modelo responde se é um convite para o usuário participar de uma reunião ou
   compromisso, e sugere um título. O título só vale se usar palavras do e-mail;
   senão, vale o assunto.

Sem hora de fim, a reunião dura 1 hora. Se já existe um evento no mesmo horário
com nome parecido, o Zane não duplica. Se o modelo diz que é um convite, mas o
dia ou o horário não está claro, o Zane não adiciona e avisa na lista do painel.

### O que a pessoa vê

- Aviso na área de trabalho: "Adicionei à agenda: Reunião com João, quinta,
  24/12, das 15:00 às 16:00".
- No painel, um cartão com os convites recentes:

  ```
  Convites do e-mail
  ✓ Reunião com João — quinta, 24/12, 15:00–16:00      [Desfazer]
    de João Silva · "Alinhamento do projeto"
  ! Café com a equipe — não adicionei: falta o horário
  ```
- No evento, a descrição diz "Adicionado pelo Zane a partir do e-mail de …,
  assunto …".

O **Desfazer** fica no painel, não no aviso: no Linux, os avisos do app não têm
botões. Um convite desfeito não volta a ser adicionado.

## Limites e segurança

- O Zane nunca responde ao e-mail nem confirma presença.
- O texto do e-mail é tratado só como conteúdo: do modelo só se aproveitam o
  "sim ou não" e o título. Um e-mail não consegue dar outra ordem ao Zane.
- No máximo 10 eventos automáticos por dia; o resto aparece na lista como não
  adicionado.
- Vale a regra de privacidade do resumo: os e-mails só vão ao Claude se a
  pessoa tiver aceitado isso.
- O corpo do e-mail não é guardado. Ficam o identificador, o remetente, o
  assunto, o evento criado e a situação.
- Sem internet ou com a agenda fora do ar, o convite fica na fila para a
  próxima checagem.

## Configuração

- `convites_automaticos`: `false` por padrão, porque o Zane é de outras pessoas
  também. Só muda no painel; um e-mail ou o roteamento do chat não a alteram.
- `convites_intervalo_min`: 15 (de 5 a 120).

## Fora deste trabalho

- Responder convites, sugerir outro horário e avisar de conflito.
- Convites pelo WhatsApp ou em imagens e PDFs.
- Adicionar com o Zane fechado (os e-mails são lidos quando ele abrir).

## Como saber que funciona

- Testes de unidade: leitura de `.ics` do Google, Outlook e Teams (fusos,
  repetição, remarcação, cancelamento), cada filtro do texto, duplicados,
  desfazer, limite diário e falhas de conexão. Gmail e Agenda sempre simulados.
- Prova com o modelo real, com uns 40 e-mails inventados, convites e não
  convites: **nenhum evento com data ou hora errada, no máximo 1 evento
  indevido, e pelo menos 80% dos convites claros adicionados**. Se não passar, o
  texto sai desta versão e ficam só os formais.
- Teste à mão com um convite de verdade, enviado pelo Miguel para ele mesmo.

## Decisões minhas, para o Miguel conferir

- 15 minutos entre as checagens e desligado por padrão.
- "Vamos nos reunir quinta às 15h?" entra na agenda, mesmo sendo uma proposta.
- Remarcar e cancelar só os eventos que o próprio Zane criou.
- Limite de 10 por dia, e a regra de aprovação da prova.

## A critério de quem implementa

Nomes internos, formato da tabela, o texto exato das mensagens e a ordem das
tarefas.
