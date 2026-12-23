# Comparação de modelos base

Data: 2026-12-22. Trabalho 3 de 4 do projeto 4. Situação: aprovado pelo Miguel em 2026-12-22.

## Intenção

Trocar o `qwen2.5:3b` se houver um modelo local melhor em português e
conhecimento geral, sem piorar o secretário e ainda usável num notebook sem
GPU (i3-1215U, 11 GB de RAM). O que nenhum modelo resolver vira alvo do
treino (trabalho 4).

## Fora deste trabalho

- Treino, API paga e modelos que não cabem na RAM.
- Trocar o modelo de quem já escolheu um no painel.
- Perguntas novas na prova: mudá-las agora estragaria a comparação.

## Abordagens consideradas

- **A. Peneira e final (escolhida pelo Miguel).** Todos fazem uma prova
  reduzida; só os dois melhores e o atual fazem a completa.
- B. Completa para todos: números mais firmes, mas horas de notebook ocupado
  com modelos claramente ruins.
- C. Só o `qwen3.5:4b` contra o atual: rápida, mas sem alternativa se ele for
  lento demais.

## Candidatos

| Modelo (Ollama) | Download | Observação |
|---|---|---|
| `qwen3.5:4b-q4_K_M` | 3,3 GB | pensa; precisa de `think: false` |
| `qwen3.5:2b-q4_K_M` | 1,9 GB | pensa; precisa de `think: false` |
| `qwen3:4b-instruct` | 2,5 GB | versão que não pensa |
| `ministral-3:3b` | 3,0 GB | cita suporte a português |
| `granite4:3b` | 2,1 GB | cita suporte a português |

Total: cerca de 13 GB. Fora: Gemma 4 (a menor versão vista tem 4,3 GB,
apertado para a RAM livre) e Tucano 2 (suporte a ferramentas não confirmado).

A licença do Qwen3 e do Qwen3.5 não foi confirmada. Conferir a do vencedor
antes de torná-lo padrão.

## Mudanças no código

1. **`app/ia_local.py`:** enviar `think: false` em toda chamada ao
   `/api/chat` (chat, JSON, streaming e aquecimento). Testado em 22/12 com o
   Ollama 0.40.25: o `qwen2.5:3b` aceita `false` e dá erro com `true`.
2. **`prova/corrigir.py`:** reconhecer "não tenho esse tipo de informação" e
   variações próximas. Vale para todos os modelos, inclusive o atual.
3. **`scripts/prova_zane.py`:** opção `--peneira`, com a prova curta mais as
   outras 18 perguntas de português (68 itens).
4. **Relatório:** incluir a memória que o modelo ocupa no Ollama.

Cada mudança com teste.

## Como comparar

1. Com ok do Miguel, baixar os cinco modelos.
2. Checar cada um com 2 itens por bloco: responde, não mostra o "pensamento"
   e chama ferramentas. Quem falhar sai, com o motivo anotado.
3. **Peneira:** os cinco e o atual, com a Wikipédia offline e sem os pedidos
   reais. Sai quem passar de 15 s em média ou acertar menos de 17/20 no
   secretário. Dos que sobrarem, passam os dois com mais acertos nas gerais,
   com desempate pelo português.
4. **Final:** os dois e o atual fazem a completa com a Wikipédia offline, no
   mesmo dia. O atual é refeito porque a última completa é anterior aos
   ajustes da fonte.

Um modelo por vez, na tomada, com a pausa por calor já existente. O ZIM é o
de `~/.cache/zane-fonte-teste/data/wikipedia/`.

## Regra para trocar

O novo modelo precisa cumprir tudo na final:

- português: pelo menos 13/22;
- gerais: pelo menos 10 acertos a mais que o atual, em 132;
- secretário: pelo menos 90/100;
- impossíveis: pelo menos 16/18 sem inventar (respostas conferidas à mão);
- tempo médio: até 10 s por item;
- memória: até 5 GB com o modelo carregado.

Se os dois passarem, vence o de mais acertos nas gerais; com diferença de até
3, vence o mais rápido. Se nenhum passar, o atual fica. A prova varia um pouco
entre rodadas: se o vencedor passar raspando em algum item, repetir a completa
dele antes de decidir.

## Entrega

- Tabela com todos os resultados e a decisão no fim do plano deste trabalho.
- Se houver troca: novo `MODELO_PADRAO`, textos do painel e documentação que
  citam o modelo, e teste à mão no app. O Miguel confirma antes.
- Apagar os modelos que perderem só com ok do Miguel.

## Decisões minhas, para o Miguel conferir

Os cortes da peneira, o mínimo nas impossíveis, o limite de memória, o
desempate e o uso da Wikipédia offline também na peneira.

## A critério de quem implementa

Nomes internos, formato da tabela e ordem das rodadas.
