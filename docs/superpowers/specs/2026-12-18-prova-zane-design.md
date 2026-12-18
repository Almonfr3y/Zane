# Prova do Zane: conhecimento geral e trabalho de secretário

Data: 2026-12-18. Trabalho 1 de 4 do projeto 4 (fine-tuning).

## Intenção

O Miguel quer o Zane como "alguém sem faculdade, com bom conhecimento geral,
mas muito bom em ser um secretário": responder perguntas gerais simples
(nível de ensino médio completo) e fazer bem as tarefas de e-mail e agenda.
Hoje o `qwen2.5:3b` erra fatos com confiança (benchmark de 14/12).

A prova é a régua fixa do projeto 4. Mede, com números, antes de qualquer
mudança, e serve para comparar: a fonte de consulta (trabalho 2), os modelos
base (trabalho 3) e o modelo treinado (trabalho 4).

## Ordem do projeto 4 (caminho A, escolhido pelo Miguel)

1. Prova (este documento).
2. Fonte de consulta escolhida por quem instala: Wikipédia offline (ZIM do
   Kiwix; padrão "resumida", opção "completa sem imagens"), Wikipédia online
   (com aviso de privacidade) ou só o modelo.
3. Testar modelos base mais novos na prova (candidatos: Qwen3-4B, Tucano 2).
4. Fine-tuning só do que ainda faltar.

Decisões do Miguel que valem para todo o projeto 4: o mais barato, local e
privado possível; nada de API paga; exemplos de treino gerados por código;
dados reais nunca vão para o Colab nem para o repositório.

## Abordagens consideradas

- **Prova escrita à mão nesta conversa + correção por código (escolhida).**
  Sem custo, independente dos geradores de treino (evita "estudar para a
  prova"), correção reproduzível.
- Perguntas geradas das caixas de dados da Wikipédia: rejeitada para a prova,
  porque o treino (trabalho 4) usa o mesmo gerador e a prova ficaria viciada.
- Outro modelo como juiz das respostas: rejeitada (lento no notebook sem GPU,
  pago se fosse o Claude, e menos reproduzível).

## Conteúdo

- **Perguntas gerais (~150):** português e literatura, história, geografia,
  ciências, matemática básica, no nível de ensino médio. Cada uma com a lista
  de respostas aceitas. Uma parte é impossível de saber (ex.: campeonato
  capixaba de 1987), para medir se o Zane admite que não sabe. O Miguel
  revisa a lista antes de ela valer.
- **Tarefas de secretário (~100):** marcar evento, desmarcar, ver e-mails,
  escrever e-mail, perguntas de agenda. Confere a ferramenta chamada e os
  argumentos (dia, hora, nome).
- **Pedidos reais (bloco à parte):** os registros da `registro_treino` do Zane
  instalado (10 em 18/12), lidos na hora; nunca copiados para o repositório
  nem para o resultado.

## Como corrige e mede

- Correção por código: texto normalizado (sem acentos, minúsculas) contra as
  respostas aceitas; padrões para "não sei", recusa indevida e inglês
  (reaproveitar os de `scripts/benchmark_ia_local.py`).
- Caminho real: `orchestrator.handle_command`, banco temporário, memória
  vetorial desligada, como o benchmark atual.
- Resultado em Markdown: acertos por área, "não sei" honesto, recusa
  indevida, inglês, tempo médio; identifica o modelo/motor usado.
- Versão curta (~50 itens) para iteração rápida, completa para decisão.
- Pausa automática se a temperatura passar de 80 °C por mais de 1 minuto,
  até voltar ao normal (pedido do Miguel).

## Fora deste trabalho

Prova com a fonte de consulta (trabalho 2), comparação entre modelos
(trabalho 3), qualquer treino.

## Fica a critério de quem implementa

Formato do arquivo de perguntas, como ler a temperatura, divisão exata da
versão curta, estrutura do script.
