# Fonte de consulta do Zane (Wikipédia offline, online ou só o modelo)

Data: 2026-12-21. Trabalho 2 de 4 do projeto 4 (fine-tuning). Antes: a prova
(`docs/superpowers/specs/2026-12-18-prova-zane-design.md`).

## Intenção

O Miguel quer o Zane com bom conhecimento geral de ensino médio. Hoje o
`qwen2.5:3b` erra fatos com confiança: na prova, 63% nas perguntas gerais
(literatura 23%, português 41%). Em vez de esperar o modelo "saber", o Zane
consulta uma fonte antes de responder e mostra de onde tirou a resposta, para
a pessoa poder conferir.

Decisões do projeto 4 que valem aqui: o mais barato, local e privado
possível; nada de API paga; dados reais nunca vão para o repositório.

## Decisões do Miguel

- **Três opções, escolhidas por quem instala:** Wikipédia offline (arquivo ZIM
  do Kiwix; padrão "resumida", opção "completa sem imagens"), Wikipédia online
  (com aviso de privacidade) ou só o modelo.
- **A resposta mostra a fonte (opção B):** abaixo da resposta, uma linha
  "Segundo a Wikipédia: *Título*" com link para o artigo. No modo offline o
  link abre o artigo de dentro do arquivo ZIM; no online, o artigo em
  pt.wikipedia.org.
- **Busca por palavras (abordagem 1, abaixo).**

## Objetivos

- Subir o acerto das perguntas gerais da prova, sem piorar as tarefas de
  secretário nem o "não sei" honesto das perguntas impossíveis.
- Funcionar sem internet no modo offline.
- Deixar claro para a pessoa de onde veio cada resposta.

## Não objetivos

- Notícias e fatos recentes (a Wikipédia offline é uma foto de alguns meses
  atrás; tudo bem).
- Índice por significado (embeddings) e reescrita da pergunta pelo modelo:
  ficam para depois, se a prova mostrar que a busca por palavras erra muito
  o artigo.
- A janela de instalação (parte 2 do design do instalador gráfico): ainda não
  existe. A escolha fica em Configurações agora; quando a janela for feita,
  ganha uma etapa que usa o mesmo código.
- Trocar o `web_research.py` (Tavily): continua como está, separado.

## Anti-objetivos (falharia mesmo funcionando)

- Mandar para a internet o texto inteiro da pergunta ou qualquer coisa de
  agenda/e-mail. No modo online só saem as palavras de busca, e só de
  perguntas de conhecimento geral.
- Mostrar "Segundo a Wikipédia" numa resposta que não usou o trecho (ex.:
  artigo errado e o modelo respondeu de cabeça).
- Deixar o Zane visivelmente mais lento: o alvo é no máximo ~2 s a mais por
  pergunta no notebook do Miguel (hoje ~6 s/item na prova).
- Download de vários GB que começa sem a pessoa pedir.

## Restrições

- Notebook sem GPU; o modelo de 3B roda no processador.
- O 3B quase nunca chama ferramenta de consulta sozinho (visto com a agenda):
  quem decide consultar é o código, não o modelo.
- O system do chat não muda entre mensagens (o Ollama reaproveita o prefixo);
  o trecho consultado entra na mensagem, como a linha da data
  (`_prompt_chat` em `app/orchestrator.py`).
- Tamanhos atuais no Kiwix (21/12/2026): `wikipedia_pt_all_mini` 1,6 GB
  (todos os artigos, só a introdução; data 2026-05) e
  `wikipedia_pt_all_nopic` 6,6 GB (completa sem imagens; 2026-05).

## Abordagens consideradas

1. **Busca por palavras no índice que já vem no ZIM (escolhida).** O código
   tira as palavras vazias da pergunta, busca, pega a introdução dos 1–2
   primeiros artigos e entrega ao modelo junto com a pergunta. Sem
   indexação nem dependência pesada; quase não acrescenta tempo. Fraqueza:
   perguntas com palavras diferentes das do artigo.
2. **Índice por significado próprio (embeddings).** Acha o artigo mesmo com
   outras palavras, mas leva horas para indexar ~1 milhão de artigos no
   processador e ocupa mais GB, em cada instalação. Rejeitada para começar.
3. **O modelo escreve os termos de busca antes.** Mais precisa, mas uma
   chamada extra do 3B por pergunta (~dobra o tempo). Fica como reforço
   possível, só para quando a busca não achar nada.

## Como funciona

### Quando consultar

No passo 5 do `orchestrator` (pergunta ao motor), antes de chamar o modelo,
com a fonte ligada:

- Hoje o código só desvia antes do passo 5 as respostas a propostas, o
  "desmarcar" claro e as perguntas de agenda; criar evento e escrever e-mail
  chegam ao modelo sem marca. Por isso entra um **filtro novo "pergunta
  consultável"**, por palavras, com testes *(decisão do Claude, por causa do
  anti-objetivo de privacidade)*. Não consulta quando há:
  - sinais de secretário: marcar/agendar/desmarcar, agenda, evento, compromisso,
    e-mail/mensagem/manda/envia/responde, endereço de e-mail, dias e horas
    ("amanhã às 15h");
  - pergunta pessoal: "meu/minha", "eu te disse", "lembra", "você" sobre o
    próprio Zane;
  - conta ou pergunta de língua sem assunto: números com operação ou "média",
    "plural de", "como se escreve" (a busca acharia artigo sem relação e
    atrapalharia o que o modelo já acerta).
- Nos demais, busca. Se a busca não devolve nada relevante, o modelo responde
  sozinho, como hoje, e a resposta sai sem linha de fonte.
- As ferramentas continuam disponíveis na mesma chamada (o trecho é só
  contexto a mais).
- Vale no caminho do chat com ferramentas, em qualquer motor (Ollama,
  servidor compatível com OpenAI, Claude). Com a pesquisa web ligada
  (`pesquisa_web_ativa`), ela tem prioridade e a fonte não é consultada
  *(decisão do Claude)*.

### Busca

- Palavras de busca: a pergunta sem acentos de pontuação e sem palavras
  vazias do português; nomes próprios mantidos.
- Offline: `libzim` (Python), busca de texto completo do próprio ZIM; se o
  arquivo não tiver índice de texto completo, cai para a busca por título.
- Online: API pública da Wikipédia em português (busca + resumo da página),
  sem chave, com tempo limite curto; sem internet, segue sem fonte.
- Trecho entregue ao modelo: introdução do(s) artigo(s), limpa de HTML,
  cortada num tamanho fixo (ordem de ~1.500 caracteres no total), com título.
- Instrução na mensagem: usar o trecho se ele responde a pergunta e
  ignorá-lo se não servir. Não empurra para "não sei", para não derrubar
  acertos que o modelo já tem sozinho *(decisão do Claude)*.

### Mostrar a fonte

- A resposta leva nos metadados `fonte: {titulo, url, tipo}` (tipo =
  offline/online). O painel mostra "Segundo a Wikipédia: *Título*" com link.
- A linha só aparece quando a resposta usou o trecho. Critério inicial
  (decisão do builder refinar com a prova): o título do artigo, ou palavras
  dele, aparecem na resposta ou a resposta tem termos do trecho que não estão
  na pergunta; senão, sem linha.
- Offline: um endpoint do backend serve o artigo do ZIM (HTML do próprio
  arquivo, que já vem sem imagens no mini/nopic), aberto numa janela/aba do
  Zane.

### Escolher e baixar

- Configurações → cartão "Fonte de consulta" com as três opções; o padrão em
  instalação nova é **só o modelo** até a pessoa escolher (para nenhum
  download começar sozinho). Na opção offline, "Resumida (1,6 GB)" vem
  marcada e "Completa sem imagens (6,6 GB)" é a alternativa.
- O Zane baixa o ZIM do Kiwix com barra de progresso, retomável, para a pasta
  de dados do usuário; confere o espaço livre antes; descobre o arquivo mais
  novo pela lista do Kiwix. Também aceita apontar um `.zim` já baixado.
- Online: aviso claro antes de ligar ("as palavras das suas perguntas de
  conhecimento geral vão para a Wikipédia").
- Cache, memória e histórico seguem **as regras de hoje**: resposta do modelo
  local não vai para o cache nem para a memória sem 👍; ter fonte não a torna
  "confiável" automaticamente *(decisão do Claude)*. Quando ela é gravada
  (Claude, ou depois do 👍), a fonte vai junto nos metadados, para a linha
  aparecer também quando a resposta vier de lá.
- O critério de "usou o trecho" roda no texto final, depois da autocrítica.

### Medir

- A prova ganha uma opção para rodar com a fonte (offline resumida, offline
  completa, online). O resultado anota qual fonte foi usada, quantas
  perguntas tiveram artigo encontrado, o acerto **por área** (para ver se
  matemática e português não pioraram) e o tempo médio.
- Sucesso: gerais acima dos 63% de referência, secretário sem cair dos 90/100,
  impossíveis com "não sei" honesto mantido (17/18), tempo dentro do alvo.

## Fica a critério de quem implementa

Lista de palavras vazias, tamanho exato do trecho, critério fino de
"usou o trecho", formato do endpoint do artigo, nome dos módulos, como
descobrir o arquivo mais novo do Kiwix, onde exatamente fica a pasta do ZIM.
