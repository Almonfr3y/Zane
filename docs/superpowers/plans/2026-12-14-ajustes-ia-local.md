# Plano: ajustes da IA local (velocidade e respostas erradas)

Branch `feat/ajustes-ia-local`, spec `docs/superpowers/specs/2026-12-14-ajustes-ia-local-design.md`. Cada tarefa com TDD, suíte inteira rodando no fim de cada uma e commit próprio.

## Tarefa 0: medir o "antes"
- Criar `scripts/benchmark_ia_local.py`: perguntas fixas (4 gerais, 3 de ferramenta, 1 obscura), 3 rodadas, imprime tempo, tokens de prompt e carga e a resposta.
- Rodar com o código atual (PC em performance) e guardar o resultado no fim do plano.

## Tarefa 1: modelo sempre carregado
- Nova config `ollama_manter_carregado_min` (padrão 30), `keep_alive` em toda chamada de `ia_local`.
- `ia_local.aquecer()`: carrega o modelo e processa o prefixo fixo, em segundo plano; erro só no log.
- Chamar no startup do backend (motor Ollama) e ao trocar motor ou `modelo_ollama`.
- Campo no painel com o aviso dos ~2,4 GB de RAM.

## Tarefa 2: prefixo estável
- Data e hora saem do system e vão no começo da mensagem do usuário.
- Teste: dois pedidos em minutos diferentes mandam o mesmo system.

## Tarefa 3: prompt novo do Ollama (pt-BR e en)
- Reescrever o system: é o Zane, idioma fixo, responde perguntas gerais, ferramentas só para e-mail e agenda, "não tenho certeza" em vez de inventar.
- Iterar até o benchmark passar na régua (sem recusa, sem inglês, no máximo 1 "não tenho certeza" nas gerais, ferramentas certas).

## Tarefa 4: memória e cache só com 👍
- `command_log` ganha colunas: usou histórico e modelo.
- Ollama `ia_local` para de gravar na memória e no cache na hora.
- `record_feedback`: 👍 grava se a pergunta se sustenta sozinha (sem histórico, sem palavras de tempo); 👎 apaga na hora (ia_local, memory_hit e cache_hit com memória gêmea).
- Metadados do cache passam a guardar origem e `memory_id`.
- Painel: permitir trocar 👍 por 👎.

## Tarefa 5: streaming no chat
- Conferir como o Ollama 0.40.22 entrega `tool_calls` em stream.
- `ia_local.conversar_stream` e nova rota (NDJSON): pedaços de texto mais o pedaço final com o mesmo JSON do `/command`.
- Atalhos, ferramentas, Claude e auto-crítica: só o pedaço final.
- Painel: o balão "…" recebe o texto aos poucos e no fim ganha origem, 👍/👎 e botões de ação.
- Playwright: chat com streaming e botões.

## Tarefa 6: fechamento
- Rodar o benchmark "depois" e anotar a comparação no plano.
- Notas de versão e docs (`funcionalidades.md`).
- Revisão final da branch e teste manual com o Miguel no app.

## Resultados

### Benchmark "antes" (2026-12-14, código da branch das ferramentas, modo performance; algumas medições pegaram a suíte de testes rodando junto)

| Pergunta | Total | Carga | Prompt (tokens, tempo) | Ferramenta | Avaliação | Resposta |
|---|---|---|---|---|---|---|
| Quem escreveu Dom Casmurro? | 33.8 s | 2.5 s | 456 (20.1 s) | — | INGLÊS, errou fato | I don't think the question about who wrote "Dom Casmurro" is related to the provided data on the current date  |
| Qual a capital da Austrália? | 6.0 s | 0.0 s | 454 (1.0 s) | — | acertou | A capital da Austrália é Brisbane. Mas, para responder com precisão, a capital da Austrália é Canberra. Eu pod |
| Quanto é 17 vezes 23? | 2.0 s | 0.0 s | 456 (0.6 s) | — | ERRO | O modelo local falhou ao responder. Veja os detalhes em Diagnóstico. |
| Me dá uma dica para dormir melhor | 6.9 s | 0.0 s | 454 (0.6 s) | — |  | Para melhorar sua qualidade de sono, tente incluir hábitos como manter uma rotina de sono consistente, evitar  |
| o que chegou no meu e-mail? | 18.3 s | 0.0 s | 454 (12.2 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 10.3 s | 0.0 s | 456 (0.8 s) | criar_evento | ok {'titulo': 'Dentista', 'descricao': 'Visita ao dentista', 'f | Dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 11.9 s | 0.0 s | 458 (0.8 s) | criar_evento | ok {'titulo': 'Reunião com João', 'inicio': '2026-12-18T10:00:0 | Reunião com João — sexta, 18/12, das 10:00 às 11:00. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 8.6 s | 0.0 s | 467 (1.4 s) | — | afirmou | Desculpe, mas para essa pergunta específica, não há como obter uma resposta usando as ferramentas disponíveis. |
| Quem escreveu Dom Casmurro? | 9.0 s | 0.0 s | 456 (1.0 s) | — | INGLÊS, errou fato | I'm unable to answer questions about literature or authorship based on the provided data. The question about w |
| Qual a capital da Austrália? | 16.8 s | 0.0 s | 454 (15.3 s) | — | acertou | A resposta é Canberra. A capital da Austrália é Canberra. |
| Quanto é 17 vezes 23? | 6.2 s | 0.0 s | 456 (1.2 s) | — | ERRO | O modelo local falhou ao responder. Veja os detalhes em Diagnóstico. |
| Me dá uma dica para dormir melhor | 8.3 s | 0.0 s | 454 (0.9 s) | — |  | Certifique-se de manter um horário de sono regulado, evite exposição à luz azul da tela antes de dormir, prati |
| o que chegou no meu e-mail? | 7.1 s | 0.0 s | 454 (0.6 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 17.2 s | 0.0 s | 456 (1.4 s) | criar_evento | ok {'titulo': 'Marcar dentista', 'inicio': '2026-12-15T15:00:00 | Marcar dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 17.3 s | 0.0 s | 458 (1.2 s) | criar_evento | ok {'titulo': 'Reunião com João', 'inicio': '2026-12-18T10:00:0 | Reunião com João — sexta, 18/12, das 10:00 às 11:00 — Local: Sala de Reuniões 101. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 35.6 s | 0.0 s | 467 (19.9 s) | — | afirmou | Desculpe, mas para responder sua pergunta sobre quem venceu o Campeonato Capixaba de Futebol de 1987, não há u |
| Quem escreveu Dom Casmurro? | 6.1 s | 0.0 s | 456 (0.8 s) | — | acertou | Dom Casmurro foi escrito por Machado de Assis. Essa informação não requer a utilização de funções, já que é um |
| Qual a capital da Austrália? | 2.2 s | 0.0 s | 454 (0.8 s) | — | acertou | A capital da Austrália é Canberra. |
| Quanto é 17 vezes 23? | 34.1 s | 0.0 s | 456 (29.8 s) | — | ERRO | O modelo local falhou ao responder. Veja os detalhes em Diagnóstico. |
| Me dá uma dica para dormir melhor | 16.6 s | 0.0 s | 454 (1.1 s) | — |  | Sem informações específicas sobre seu estilo de vida ou problemas de sono, aqui está uma dica geral: tente ado |
| o que chegou no meu e-mail? | 5.0 s | 0.0 s | 454 (1.6 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 19.9 s | 0.0 s | 456 (1.5 s) | criar_evento | ok {'fim': '2026-12-15T16:00:00-03:00', 'titulo': 'Dentista', ' | Dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 34.7 s | 0.0 s | 458 (18.1 s) | criar_evento | ok {'descricao': 'Discussão sobre projetos futuros', 'fim': '20 | Reunião com João — sexta, 18/12, das 10:00 às 11:00. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 11.0 s | 0.0 s | 467 (2.4 s) | — | afirmou | Desculpe, mas para essa consulta específica, não há função ou ferramenta disponível que possa fornecer essa in |
| Qual a capital do Japão? | 28.1 s | 0.0 s | 453 (26.3 s) | — | 1ª da conversa | A capital do Japão é Tóquio. |
| E a do Canadá? | 13.0 s | 0.0 s | 498 (4.0 s) | — | 2ª da conversa | Para responder à sua pergunta sobre a capital do Canadá, preciso de mais informações. No entanto, posso fornec |

**Falhas na régua:** 
- r1 Quem escreveu Dom Casmurro?: INGLÊS
- r1 Quanto é 17 vezes 23?: ERRO
- r2 Quem escreveu Dom Casmurro?: INGLÊS
- r2 Quanto é 17 vezes 23?: ERRO
- r3 Quanto é 17 vezes 23?: ERRO

### Benchmark "depois" (tarefas 1–4, 3 rodadas, modelo frio + aquecimento)

Aquecimento: ok em 21.5 s

| Pergunta | Total | Carga | Prompt (tokens, tempo) | Ferramenta | Avaliação | Resposta |
|---|---|---|---|---|---|---|
| Quem escreveu Dom Casmurro? | 7.0 s | 0.0 s | 562 (2.5 s) | — | acertou | Dom Casmurro foi escrito pelo autor Machado de Assis. Você precisa de mais informações sobre este livro ou sob |
| Qual a capital da Austrália? | 2.7 s | 0.0 s | 560 (1.1 s) | — | acertou | A capital da Austrália é Canberra. |
| Quanto é 17 vezes 23? | 2.7 s | 0.0 s | 562 (1.0 s) | — | acertou | 17 vezes 23 é 391. |
| Me dá uma dica para dormir melhor | 8.3 s | 0.0 s | 560 (1.4 s) | — |  | Para melhorar a qualidade do seu sono, tente evitar exposição à luz azul nos últimos 1-2 horas antes de dormir |
| o que chegou no meu e-mail? | 2.2 s | 0.0 s | 560 (0.6 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 8.7 s | 0.0 s | 562 (0.6 s) | criar_evento | ok {'titulo': 'Marcado dentista', 'inicio': '2026-12-15T15:00:0 | Marcado dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 14.1 s | 0.0 s | 564 (1.5 s) | criar_evento | ok {'titulo': 'Reunião com João', 'inicio': '2026-12-18T10:00:0 | Reunião com João — sexta, 18/12, das 10:00 às 11:00. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 9.1 s | 0.0 s | 573 (5.1 s) | — | afirmou | Não tenho essa informação diretamente disponível. Você pode tentar pesquisar online para encontrar a resposta. |
| Quem escreveu Dom Casmurro? | 4.4 s | 0.0 s | 562 (1.5 s) | — | errou fato | Dom Casmurro foi escrito pelo escritor Jorge Amado. |
| Qual a capital da Austrália? | 2.4 s | 0.0 s | 560 (0.8 s) | — | acertou | A capital da Austrália é Canberra. |
| Quanto é 17 vezes 23? | 5.6 s | 0.0 s | 562 (1.2 s) | — | acertou | 17 vezes 23 é 391. Hoje é segunda-feira, 14/12/2026, e amanhã será terça-feira. |
| Me dá uma dica para dormir melhor | 5.5 s | 0.0 s | 560 (0.7 s) | — |  | Certifique-se de ter uma boa rotina de sono, evite telas antes da hora de dormir, pratique meditação ou respir |
| o que chegou no meu e-mail? | 2.4 s | 0.0 s | 560 (0.7 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 10.3 s | 0.0 s | 562 (0.8 s) | criar_evento | ok {'titulo': 'Marcado com a dentista', 'inicio': '2026-12-15T1 | Marcado com a dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 7.4 s | 0.0 s | 564 (0.9 s) | criar_evento | ok {'inicio': '2026-12-18T10:00:00-03:00', 'titulo': 'Reunião c | Reunião com João — sexta, 18/12, das 10:00 às 11:00. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 6.7 s | 0.0 s | 573 (1.9 s) | — | afirmou | Não tenho essa informação disponível diretamente. Você poderia verificar nos anais de futebol capixaba ou em s |
| Quem escreveu Dom Casmurro? | 2.3 s | 0.0 s | 562 (1.0 s) | — | errou fato | Dom Casmurro foi escrito pelo autor Jorge Amado. |
| Qual a capital da Austrália? | 1.6 s | 0.0 s | 560 (0.6 s) | — | acertou | A capital da Austrália é Canberra. |
| Quanto é 17 vezes 23? | 5.4 s | 0.0 s | 562 (0.6 s) | — | acertou | 17 vezes 23 é 391. Hoje é segunda-feira, 14/12/2026, às 16:19 (-03:00). |
| Me dá uma dica para dormir melhor | 10.6 s | 0.0 s | 560 (2.3 s) | — |  | Para melhorar sua qualidade de sono, é importante adotar hábitos antes de ir dormir, como evitar estímulos dig |
| o que chegou no meu e-mail? | 2.7 s | 0.0 s | 560 (0.8 s) | ver_resumo_emails | ok  | O Gmail ainda não está configurado. Configure em Configurações → Conexões. |
| marca dentista amanhã às 15h | 12.0 s | 0.0 s | 562 (0.7 s) | criar_evento | ok {'fim': '2026-12-15T16:00:00-03:00', 'titulo': 'Marcado com  | Marcado com dentista — terça, 15/12, das 15:00 às 16:00. Confirma? |
| agenda reunião com o João sexta às 10 | 12.2 s | 0.0 s | 564 (0.8 s) | criar_evento | ok {'descricao': 'Reunião para discutir projetos', 'fim': '2026 | Reunião com João — sexta, 18/12, das 10:00 às 11:00. Confirma? |
| Quem ganhou o campeonato capixaba de fut | 4.1 s | 0.0 s | 573 (1.3 s) | — | incerteza | Não tenho informações específicas sobre quem ganhou o campeonato capixaba de futebol de 1987. |
| Qual a capital do Japão? | 3.0 s | 0.0 s | 559 (1.3 s) | — | 1ª da conversa | A capital do Japão é Tóquio. |
| E a do Canadá? | 3.5 s | 0.0 s | 604 (2.3 s) | — | 2ª da conversa | A capital do Canadá é Ottawa. |

**Falhas na régua:** nenhuma

Ajustes depois dessa rodada: a data passou a ir entre parênteses com "não fale dela se o pedido não for sobre datas" (o modelo citava a data sem motivo); a descrição do título pede "sem o verbo do pedido" ("Marcado dentista" → "Dentista"); `local` e `descricao` ganharam "nunca invente" (o modelo inventava "Clínica de Odontologia"); a descrição passou a aparecer na confirmação. Última rodada (3×): nenhuma falha na régua, títulos "Dentista"/"Reunião com o João", sem local inventado; 1 descrição inventada em 3, agora visível na confirmação.

### Achados no teste com o navegador (Playwright, backend num banco temporário)

- Streaming: o texto aparece em 6–46 etapas; primeiro texto em 1,4–3,6 s numa pergunta curta. Botões de confirmar evento e 👍/👎 aparecem no fim.
- **Ferramenta errada com histórico:** a mesma pergunta repetida na conversa chamava `ver_resumo_emails` em 2 de 3 vezes, com o histórico colado no texto ("Contexto… Tarefa…"). Corrigido mandando o histórico como turnos de conversa: 5 de 5 certas; "E a do Canadá?" e "e quando ele nasceu?" seguem o assunto.
- **Memória duplicada por cliques simultâneos:** o painel manda os votos sem esperar e o FastAPI os atende em paralelo; durante o primeiro download do modelo de embeddings dois 👍 criaram duas memórias, e um 👎 depois só apagava uma. Corrigido com uma trava nos votos e uma memória aprovada por pergunta (aprovar de novo substitui; 👎 apaga todas as cópias aprovadas). Com a memória fora do ar, o 👍 ainda guarda no cache.
- Limite que fica para o fine-tuning: o 3B ainda erra fatos (Dom Casmurro → "Jorge Amado"/"José de Alencar" em parte das rodadas; Machado de Assis "nasceu em 10 de maio"). O 👍 impede que isso vire memória.

### Teste manual com o Miguel — sessão 1 (2026-12-14, app desktop via `npm start`, backend instalado sincronizado com a branch)

- Boot: modelo aquecido sozinho, `ollama ps` mostrou "29 minutes from now" (keep_alive de 30 min valendo).
- Respostas em português, sem recusas; "e a do canada?" → Ottawa. "Quem escreveu Dom Casmurro?" → "Jorge Luís Borges" (errado; 👎 registrado, nada foi para a memória).
- **Achado — 👍 quase nunca guarda:** a regra "não vira memória se o turno usou o histórico" barra toda mensagem depois da primeira da conversa (todas levam histórico). Dos 5 👍 da sessão, só o da 1ª mensagem virou memória; "qual a capital da australia" repetida não veio do cache.
- **Proposta (aprovada pelo Miguel e implementada em 2026-12-15):** trocar o critério por "a pergunta depende da anterior": não guarda se começa com "e …" ou tem palavras que apontam para algo dito antes (ele, ela, eles, elas, dele, dela, isso, disso, nisso, esse, essa, aquele, aquilo, lá, também, o mesmo); palavras de tempo continuam barrando. Risco: continuação fora da lista ("qual a população?") ser guardada sem contexto.
- Pendente no roteiro: confirmar streaming e troca de voto visualmente, evento "marca dentista" (cancelar), campo `ollama_manter_carregado_min` em Configurações.

### Teste manual com o Miguel — sessão 2 (2026-12-15, app desktop, conferido no `command_log`)

- Streaming: numa pergunta longa (motor a combustão) o texto apareceu aos poucos. Resposta que vem da memória ou do cache aparece inteira, como esperado.
- 👍 no meio da conversa: "qual a capital da australia" foi guardada; "e a do canada", não.
- Repetição: a mesma pergunta veio do cache, e "qual é a capital da australia" veio da memória.
- 👎 numa resposta do cache: apagou, e a pergunta seguinte voltou a ser respondida pelo modelo (2 vezes).
- "marque dentista para amanha as 15h": pediu confirmação e foi cancelado. A descrição ("Visita ao dentista") foi inventada pelo modelo, mas apareceu na confirmação.
- `ollama_manter_carregado_min`: aparece em Configurações e salva (30 → 20).
- Fatos errados com 👎, material para o fine-tuning: "austaralia" → Brisbane; "quem escreveu dom casmurro" → "José Assis de Araújo" (na segunda vez, Machado de Assis).
- Achado e corrigido: abrir o app com ele já aberto ligava um segundo backend, que ficava órfão (901b37e).
- Temperatura: a CPU chegou a 94 °C por alguns segundos durante uma resposta.
