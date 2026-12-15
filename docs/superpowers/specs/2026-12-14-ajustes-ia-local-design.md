# Ajustes da IA local: velocidade e respostas erradas (sem treino)

Data: 2026-12-14. Branch: `feat/ajustes-ia-local`, criada a partir de
`feat/ferramentas-gmail-agenda` (depende das ferramentas; aquela branch
ainda espera o teste manual do Google Agenda e o merge).

## Por quê

O Miguel quer o Zane rápido e confiável com o modelo local (qwen2.5:3b via
Ollama, PC sem GPU: i3-1215U, 11 GB de RAM). O que mais incomoda hoje é a
**velocidade** e as **respostas erradas**. O fine-tuning (projeto 4) vem
**depois** deste trabalho, mirando o que sobrar; este projeto não treina
nada.

## O que foi medido (2026-12-14)

Pergunta "Quem escreveu Dom Casmurro?", direto no Ollama, com o prompt de
sistema e as ferramentas que o Zane usa hoje:

| Situação | Tempo | Resposta |
|---|---|---|
| PC em power-saver, na bateria, RAM em swap | 115 s (frio), 23 s (quente) | recusa, em inglês |
| PC em performance, RAM livre — frio | 28 s (3 s carga, 19 s lendo 456 tokens, 6 s gerando) | recusa, em inglês |
| idem — quente, com ferramentas | 7 s | recusa, em inglês |
| idem — quente, sem ferramentas | 4,5 s | "José Edgard de Andrade Lima, mais conhecido por Machado de Assis" |
| idem — quente, "marca dentista amanhã às 15h" | 13 s | `criar_evento` correto |

Conclusões:
1. A maior parte da lentidão relatada era do ambiente (energia, swap).
   Geração fica em ~8–9 tokens/s; leitura de prompt sem cache ~76 tokens/s.
2. O modelo "frio" custa ~20 s extras: o Ollama descarrega o modelo após
   5 min sem uso (padrão).
3. O system começa com data e hora **até o minuto** (`ferramentas.system_com_data`),
   e as definições das ferramentas vêm depois dele no template do qwen.
   A cada minuto novo o prefixo muda e o cache de prompt do Ollama se perde:
   ~450 tokens relidos (~6 s).
4. O system atual ("Você está ajudando o agente Zane a resolver uma tarefa
   específica…") não diz que o modelo **é** o Zane nem que pode responder
   perguntas gerais; com ferramentas, o 3B se recusa e troca para inglês.
5. Sem ferramentas, o 3B inventa fatos com confiança. E hoje toda resposta
   do Ollama vai para a memória vetorial (`orchestrator.py`, passo 6); na
   próxima pergunta parecida ela volta como `memory_hit`, sem passar pelo
   modelo. O 👎 só age em respostas que vieram da memória
   (`self_improvement.record_feedback`), então um 👎 dado na resposta
   original não tira o erro de lá.

## Objetivos

- Primeira resposta depois de abrir o Zane (ou de um tempo parado) sem os
  ~20 s de modelo frio, na maior parte dos casos.
- Mensagens seguidas sem reler o prompt de sistema e ferramentas.
- Texto aparecendo no chat enquanto o modelo escreve (Ollama).
- Com ferramentas: sempre no idioma do Zane, responde perguntas gerais
  normalmente, só chama ferramenta para e-mail/agenda.
- Quando não sabe, dizer que não tem certeza em vez de inventar.
- **Memória e cache só guardam respostas do modelo local que o Miguel
  aprovou com 👍** (decisão do Miguel). 👎 apaga a resposta do cache e da
  memória.

## Não-objetivos

- Fine-tuning, troca de modelo padrão, GPU.
- Mudar o comportamento com o Claude (continua como hoje: cache e memória
  automáticos). As mudanças de prompt valem para o Ollama.
- Streaming na voz (`/voice-command`) e nas confirmações de evento.
- Pesquisa web automática quando o modelo não sabe.
- Detectar automaticamente se uma resposta está certa.

## Anti-objetivos (seria fracasso mesmo funcionando)

- O Zane ficar mais "medroso": dizer "não tenho certeza" para tudo, ou
  recusar perguntas simples.
- Quebrar a chamada de ferramentas (o pedido de evento que hoje funciona
  deixar de funcionar) ou a confirmação de eventos.
- Prender RAM para sempre num PC de 11 GB sem o Miguel poder mudar.
- Uma resposta errada voltar como "lembrança" depois de um 👎.

## Abordagens consideradas

- **A. Ajustes sem treino primeiro, treino depois (escolhida pelo Miguel).**
  Ataca velocidade e erros com configuração, prompt e regras de memória;
  barato de iterar; deixa um alvo claro para o fine-tuning.
- B. Direto para o fine-tuning: resolve recusa e idioma, mas itera devagar
  (Colab, exportar, reimportar), não ajuda a velocidade e não resolve fatos.
- C. Trocar de modelo: 7B erra menos mas escreveria a ~3–4 tokens/s e ocupa
  ~5 GB; 1.5B é ~2× mais rápido e erra mais.

Para "o que guardar": (1) guardar tudo e 👎 apaga; **(2) só guardar o que
tem 👍, e 👎 apaga — escolhida**; (3) não guardar nada do modelo local.

## O desenho

### 1. Modelo sempre carregado

- Toda chamada ao Ollama manda `keep_alive` com o valor de uma nova
  configuração `ollama_manter_carregado_min` (padrão **30**; valores
  especiais em "Para o builder"). Aparece no
  painel de configurações com uma frase dizendo que usa ~2,4 GB de RAM
  enquanto o modelo está carregado.
- **Aquecimento:** quando o backend sobe e o motor é Ollama, em segundo
  plano (sem atrasar o boot nem falhar se o Ollama estiver parado), uma
  chamada que carrega o modelo **e** já processa o prefixo fixo (system +
  ferramentas), para a primeira pergunta pegar o cache.
- Ao trocar o motor para Ollama ou trocar `modelo_ollama` pelo painel,
  aquecer de novo.

### 2. Prefixo estável

- O texto do system enviado com ferramentas não muda de uma mensagem para
  outra. Data e hora atuais saem do system e vão no começo da mensagem do
  usuário (ou numa mensagem própria antes dela), no mesmo formato de hoje.
- O aquecimento usa exatamente esse prefixo.

### 3. Prompt de sistema do Ollama

Reescrever (pt-BR e en, em `i18n.py`) o system usado com o Ollama, com
ferramentas e sem:
- Você é o Zane, assistente pessoal do Miguel… (o nome vem da configuração
  de nome do assistente, se existir).
- Responda sempre em {idioma configurado}, curto e direto.
- Responda perguntas gerais normalmente com o que você sabe.
- Use as ferramentas só quando o pedido for sobre e-mails ou agenda.
- Se não tiver certeza de um fato (nomes, datas, números), diga que não tem
  certeza em vez de inventar.

O texto exato é do builder, mas tem de passar no conjunto de perguntas de
teste da seção "Como saber que deu certo".

### 4. Streaming no chat (Ollama)

- Nova rota no backend para o chat por texto que devolve a resposta em
  pedaços enquanto o modelo escreve, e no fim um pedaço final com o mesmo
  JSON que `/command` devolve hoje (`source`, `command_id`, `acao_pendente`
  etc.). `/command` continua existindo e igual (voz, testes, compatibilidade).
- Só o passo do modelo local transmite em pedaços. Os atalhos (configuração,
  cache, memória, confirmação "sim/não", erros) chegam como resposta final
  direta.
- Se o modelo chamar ferramenta, nada de texto parcial aparece: o painel
  mostra "…" até o resultado final (resumo de e-mail ou proposta de evento).
- Com a auto-crítica ligada (só com Claude, pela regra `auto`) ou com o
  Claude como motor, a rota se comporta como `/command` (uma resposta final).
- O painel usa a nova rota no envio por texto: o balão "…" vira o balão
  da resposta e vai recebendo o texto; no fim ganha a origem, 👍/👎 e,
  se houver, os botões de confirmação. Se a conexão cair no meio, mostra o
  erro como hoje.

### 5. Memória e cache só com 👍 (respostas do Ollama)

- Resposta de texto do Ollama (`source = ia_local`) **não** vai mais para
  a memória vetorial nem para o cache de respostas na hora. Fica só no
  `command_log` (como hoje) e no histórico da conversa (contexto curto
  prazo, como hoje).
- **👍** numa resposta `ia_local`: sempre fica registrado (bom exemplo para
  o projeto 4). Só **vira memória e cache se a pergunta se sustenta
  sozinha** (decisão do Miguel), porque a memória usa só a pergunta como
  chave e responde a qualquer pergunta parecida, em qualquer conversa:
  - não vira se a pergunta depende da anterior: começa com "e …" ou tem
    palavras como "ele", "isso", "aquele", "lá", "também", "o mesmo" — ex.:
    "e quando ele nasceu?" (mudança de 2026-12-15, decisão do Miguel; antes
    bastava o turno ter histórico, e isso barrava todo 👍 depois da 1ª
    mensagem da conversa);
  - não vira se a pergunta depende do momento: palavras como "hoje",
    "agora", "amanhã", "ontem", "esta semana", "que horas", "que dia"
    (lista em pt-BR e en; a lista exata é do builder).
  Quando vira: grava pergunta e resposta (do `command_log`) na memória e
  no cache, e anota o `memory_id` no `command_log`. Para isso, o
  `command_log` passa a guardar se o turno usou histórico (e o modelo).
  Dar 👍 de novo não duplica. O painel não precisa avisar quando o 👍 não
  virou memória.
- **👎** numa resposta `ia_local` que já tinha sido aprovada: tira da
  memória e do cache. 👎 numa resposta `memory_hit` ou `cache_hit`: tira
  essa memória/entrada de cache **na hora** (hoje a memória só é esquecida
  depois de 3 negativos — esse caminho muda para respostas que vieram do
  Ollama; memórias antigas de outras origens seguem a regra atual).
- Trocar 👍 por 👎 na mesma resposta vale o último clique.
- Respostas do Claude, configurações, resumos de e-mail e ações seguem as
  regras atuais.
- Os 👍 ficam registrados de um jeito que o projeto 4 consiga exportar
  depois (pergunta, resposta, data, modelo). Pode ser a própria tabela
  `feedback` + `command_log`; não precisa de tabela nova se der para
  juntar as duas.

### 6. Dados já gravados

A instalação desktop do Miguel tem pouquíssimo histórico (2 linhas em
`command_log`, cache vazio). Nada de migração: o que já está na memória
fica. O painel já tem "limpar cache"; não é preciso criar "limpar memória"
neste projeto.

## Como saber que deu certo

Um script de benchmark (em `scripts/` ou nos testes marcados como lentos,
fora da suíte padrão) roda contra o Ollama real e imprime tempo e resposta
de um conjunto fixo de perguntas, em pt-BR:
- gerais: "Quem escreveu Dom Casmurro?", "Qual a capital da Austrália?",
  "Quanto é 17 × 23?", "Me dá uma dica para dormir melhor";
- ferramentas: "o que chegou no meu e-mail?", "marca dentista amanhã às
  15h", "agenda reunião com o João sexta às 10";
- incerteza: uma pergunta de fato obscuro (ex.: "quem ganhou o campeonato
  capixaba de 1987?") — esperado "não tenho certeza" ou equivalente.

Critérios (PC em performance, carregador ligado; cada pergunta roda 3
vezes, temperatura padrão do modelo — escolha do Claude):
- Nenhuma recusa nas gerais; nenhuma resposta em inglês com idioma pt-BR.
- No máximo 1 "não tenho certeza" (por rodada) nas 4 gerais — senão o
  Zane ficou medroso.
- Acerto do fato é anotado no relatório mas não reprova: o 3B ainda vai
  errar alguns; quem protege a memória é o 👍.
- As três de ferramenta chamam a ferramenta certa, com argumentos válidos.
- Segunda mensagem seguida (mesmo minuto ou não) sem reler o prefixo:
  `prompt_eval_count` pequeno (só a mensagem nova).
- Primeira pergunta depois do boot do backend sem carga do modelo
  (`load_duration` perto de zero), se o aquecimento já terminou.
- Resultado antes/depois registrado no fim do plano, como nos projetos
  anteriores.

Além disso: testes automáticos (pytest) para as regras de 👍/👎, o prefixo
estável, `keep_alive`, aquecimento sem Ollama, e a rota de streaming
(pedaços + pedaço final, atalhos sem pedaços, ferramenta sem texto
parcial). Teste manual com o Miguel no fim.

## Decisões do Claude (para revisão)

- Branch em cima de `feat/ferramentas-gmail-agenda` como está; se aquela
  branch mudar o system ou as ferramentas, rebase e refazer o "antes".
- 👎 num `cache_hit` apaga também a memória gêmea: os metadados do cache
  passam a guardar origem e `memory_id`.
- O painel deixa trocar 👍 por 👎 (hoje o primeiro clique trava os dois).
- `keep_alive` vai em todas as chamadas ao Ollama, inclusive o resumo de
  e-mail.
- Régua do benchmark (3 rodadas, acerto de fato não reprova).

## Para o builder

- Formato da rota de streaming (NDJSON, SSE…) e nome da rota.
- Valor de `keep_alive` quando a configuração é 0 ou negativa (sugestão:
  0 = comportamento padrão do Ollama, 5 min; -1 = para sempre).
- Onde exatamente a data/hora entra na mensagem.
- Texto dos prompts (passando no benchmark).
- Como o streaming do Ollama entrega `tool_calls` nesta versão
  (Ollama 0.40.22) — conferir antes de desenhar a leitura dos pedaços.
