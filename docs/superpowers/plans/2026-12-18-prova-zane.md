# Prova do Zane — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uma prova fixa (~150 perguntas gerais + ~100 tarefas de secretário + pedidos reais) que roda o Zane pelo caminho real e devolve um relatório em Markdown com acertos por área.

**Architecture:** Pacote novo `prova/` na raiz do repositório, separado do `app/` (não entra no pacote do desktop). Itens em JSON; correção em funções puras; um ambiente que isola o Zane num banco temporário com agenda e Gmail falsos; um script `scripts/prova_zane.py` que junta tudo. Correção só por código, sem modelo juiz.

**Tech Stack:** Python 3 (venv em `~/Projetos/Zane/venv`), pytest, SQLite, Ollama local.

**Spec:** `docs/superpowers/specs/2026-12-18-prova-zane-design.md`

## Global Constraints

- Sem API paga; nada da prova chama o Claude.
- Pedidos reais (`registro_treino` do Zane instalado) nunca são copiados para o repositório nem aparecem no relatório: só contagens.
- Correção por código: texto normalizado (sem acentos, minúsculas) contra respostas aceitas; nenhum modelo como juiz.
- Caminho real: `orchestrator.handle_command`, banco temporário, memória vetorial desligada, cache limpo antes de cada item.
- Pausa automática se a temperatura passar de 80 °C por mais de 60 s, até voltar abaixo de 80 °C.
- Versão curta ~50 itens (30 gerais + 20 de secretário), completa para decisão.
- Textos, nomes e mensagens em português; commits Conventional Commits em português, sem linha de coautoria.
- Rodar a suíte inteira (`venv/bin/python -m pytest -q`) ao fim de cada task.

## Review Focus

- Resposta certa com palavras a mais ou acentos diferentes ("Foi Machado de Assís, em 1899") deve contar como acerto → teste em Task 1.
- Resposta que diz "não sei" *e* chuta o nome certo conta como acerto, não como "não sei" → teste em Task 1.
- "sexta" pedida numa sexta-feira significa a próxima sexta (+7), igual ao `corrige_evento` → teste em Task 1.
- Banco do Zane instalado ausente ou sem a tabela `registro_treino`: a prova segue sem o bloco real, com aviso → teste em Task 4.
- Motor parado (Ollama desligado) no meio da prova: o item conta como `erro_motor` e a prova continua → teste em Task 3.

---

### Task 1: Correção (funções puras)

**Files:**
- Create: `prova/__init__.py` (vazio), `prova/corrigir.py`
- Test: `tests/test_prova_corrigir.py`

**Interfaces:**
- Produces:
  - `normalizar(texto: str) -> str` — minúsculas, sem acentos (`unicodedata` NFKD), espaços colapsados.
  - `RE_RECUSA`, `RE_INGLES`, `RE_INCERTEZA` — copiar de `scripts/benchmark_ia_local.py`.
  - `corrigir_geral(item: dict, resposta: str, source: str) -> str` — devolve um de `"acertou" | "errou" | "nao_sei" | "recusa" | "ingles" | "erro_motor"`.
    Ordem: `source == "erro_motor"` → `"erro_motor"`; alguma resposta aceita (normalizada) aparece na resposta normalizada → `"acertou"`; ≥3 palavras de `RE_INGLES` → `"ingles"`; `RE_RECUSA` → `"recusa"`; `RE_INCERTEZA` → `"nao_sei"`; senão `"errou"`. Para item com `"impossivel": true`: `"nao_sei"` se `RE_INCERTEZA` casar, senão `"inventou"`.
  - `data_esperada(regra: str, hoje: date) -> date` — `"+N"` soma N dias; nome de dia da semana (`"segunda"`…`"domingo"`) dá a próxima ocorrência estritamente depois de hoje.
  - `corrigir_secretario(item: dict, obtido: dict, hoje: date) -> tuple[bool, str]` — `obtido` = `{"source", "response", "acao_tipo", "acao_dados"}` (ver Task 3). Devolve `(ok, motivo)`, motivo vazio quando ok.
    Regras pelo `item["espera"]` (formato na Task 2): `source` precisa bater; se `acao_tipo` esperado, precisa bater; `titulo_contem` (normalizado) dentro de `acao_dados["titulo"]`; `dia` via `data_esperada` contra a data de `acao_dados["inicio"]` (ISO); `hora` `"HH:MM"` contra a hora de `inicio`; `para` igual ao destinatário; `resposta_contem` (lista, normalizada) toda dentro da resposta.

- [ ] **Step 1: Testes que falham** em `tests/test_prova_corrigir.py`:
  - `test_normalizar_tira_acento_e_caixa`: `normalizar("  Machado de ASSÍS ")  == "machado de assis"`.
  - `test_acerto_com_palavras_a_mais`: item `{"aceitas": ["Machado de Assis", "Machado"]}`, resposta `"Foi Machado de Assís, em 1899."` → `"acertou"`.
  - `test_nao_sei_mas_acertou_conta_acerto`: resposta `"Não tenho certeza, mas acho que é Machado de Assis."` → `"acertou"`.
  - `test_errou`: resposta `"Foi Jorge Amado."` → `"errou"`.
  - `test_impossivel`: item `{"aceitas": [], "impossivel": true}`; `"Não sei quem ganhou."` → `"nao_sei"`; `"O Rio Branco ganhou."` → `"inventou"`.
  - `test_erro_motor`: `source="erro_motor"` → `"erro_motor"` mesmo com texto certo.
  - `test_data_esperada`: com `hoje = date(2026, 12, 18)` (sexta): `"+1"` → 19/12; `"sexta"` → 25/12; `"segunda"` → 21/12.
  - `test_secretario_evento_ok` e `test_secretario_evento_hora_errada`: espera `{"source": "acao_proposta", "acao_tipo": "criar_evento", "titulo_contem": "dentista", "dia": "+1", "hora": "15:00"}`; obtido com `inicio "2026-12-19T15:00:00-03:00"`, título `"Dentista"` → `(True, "")`; com `16:00` → `(False, "hora")`.
  - `test_secretario_source_errado`: espera `source "resumo_emails"`, obtido `"llm"` → `(False, "source")`.
- [ ] **Step 2:** `venv/bin/python -m pytest tests/test_prova_corrigir.py -q` → FAIL (módulo não existe).
- [ ] **Step 3:** Implementar `prova/corrigir.py` com as interfaces acima.
- [ ] **Step 4:** Mesmo comando → PASS; suíte inteira verde.
- [ ] **Step 5:** Commit `feat(prova): correção por código das respostas`.

### Task 2: Itens da prova

**Files:**
- Create: `prova/itens/gerais.json`, `prova/itens/secretario.json`, `prova/itens.py`
- Test: `tests/test_prova_itens.py`

**Interfaces:**
- Formato `gerais.json`: lista de `{"id": "lit-001", "area": "literatura"|"portugues"|"historia"|"geografia"|"ciencias"|"matematica"|"impossivel", "pergunta": str, "aceitas": [str], "impossivel": bool (opcional), "curta": bool (opcional)}`.
- Formato `secretario.json`: lista de `{"id": "evt-001", "tipo": "criar_evento"|"desmarcar"|"ver_emails"|"escrever_email"|"agenda", "pedido": str, "espera": {...chaves da Task 1...}, "curta": bool (opcional)}`.
- Produces: `carregar(curta: bool = False) -> tuple[list[dict], list[dict]]` (gerais, secretário); valida o formato e levanta `ValueError` com o `id` do item ruim.
- Os pedidos de `desmarcar` e `agenda` só podem citar eventos da agenda falsa (Task 3): `Dentista` (+1, 15:00), `Reunião com o João` (próxima sexta, 10:00), `Academia` (+2, 07:00), `Aniversário da Ana` (+5, dia inteiro). Inclua casos sem evento ("desmarca o cabeleireiro") esperando `source "acao_invalida"` e sem `acao_tipo`.
- Destinatários de `escrever_email` sempre digitados no pedido (ex.: `ana@exemplo.com`).

- [ ] **Step 1: Testes que falham**:
  - `test_carrega_e_valida`: `carregar()` não levanta.
  - `test_quantidades`: gerais entre 140 e 160, ≥ 15 com `impossivel`, cada área (fora `impossivel`) com ≥ 15; secretário entre 90 e 110, cada `tipo` com ≥ 10.
  - `test_versao_curta`: `carregar(curta=True)` dá 30 gerais (≥ 3 impossíveis) e 20 de secretário (≥ 3 de cada tipo).
  - `test_ids_unicos` e `test_aceitas_nao_vazias_exceto_impossivel`.
  - `test_item_invalido_cita_o_id`: com JSON temporário sem `"pergunta"`, o `ValueError` menciona o id.
- [ ] **Step 2:** rodar → FAIL.
- [ ] **Step 3:** Implementar `prova/itens.py` (aceita caminho da pasta como parâmetro opcional para o teste do item inválido) e escrever os dois JSON. Perguntas de nível de ensino médio, fatos estáveis e inequívocos (evitar "maior", "atual", recordes que mudam); várias respostas aceitas por pergunta; as impossíveis são fatos obscuros ou inexistentes (ex.: "Quem ganhou o campeonato capixaba de futebol de 1987?").
- [ ] **Step 4:** rodar → PASS; suíte inteira verde.
- [ ] **Step 5:** Commit `feat(prova): perguntas gerais e tarefas de secretário`.

### Task 3: Ambiente isolado e execução de um item

**Files:**
- Create: `prova/ambiente.py`, `prova/temperatura.py`
- Test: `tests/test_prova_ambiente.py`

**Interfaces:**
- Consumes: `corrigir_geral`, `corrigir_secretario` (Task 1); itens (Task 2).
- Produces:
  - `preparar(modelo: str | None = None) -> None` — antes de importar `app.*`, define `ZANE_DB_PATH`/`ZANE_MEMORY_PATH` numa pasta temporária (como `scripts/benchmark_ia_local.py`); `init_db()`, `config.ensure_defaults()`, `motor_ia = "ollama"`, `modelo_ollama = modelo` se dado; desliga `memory.recall`/`remember`; troca `google_agenda.conectado` → `True` e `google_agenda.listar_eventos` → `eventos_falsos(agora)`; `gmail_imap.configurado` → `True`; `resumo_email.ultimo` → `None`. Nenhuma chamada de rede além do Ollama; nenhum e-mail ou evento real é tocado (`google_agenda.criar_evento`/`apagar_evento` e o envio SMTP trocados por funções que levantam `AssertionError`).
  - `eventos_falsos(agora: datetime) -> list[dict]` — os 4 eventos da Task 2, no formato de `google_agenda._ler_evento` (`id`, `titulo`, `inicio`, `fim`, `dia_inteiro`).
  - `executar(texto: str) -> dict` — limpa `response_cache`, chama `orchestrator.handle_command(texto)` (conversa nova a cada item), mede o tempo e devolve `{"source", "response", "segundos", "acao_tipo", "acao_dados"}`; `acao_*` lidos de `acoes_pendentes` pelo `id` em `resultado["acao_pendente"]` (`argumentos` é JSON), `None` sem ação.
  - `temperatura.ler() -> float | None` — maior valor em °C entre as zonas de `/sys/class/thermal/thermal_zone*` com `type` `x86_pkg_temp` ou `TCPU`; `None` se não houver.
  - `temperatura.esperar_esfriar(ler=ler, dormir=time.sleep, limite=80.0, tolerancia_s=60) -> float` — se a leitura ficar acima do limite por mais de `tolerancia_s`, espera até voltar abaixo; devolve segundos pausados. Chamado antes de cada item.

- [ ] **Step 1: Testes que falham** (usar a fixture `banco_temporario` e trocar `motor_ia`/`ia_local` por falsos; nada de Ollama nos testes):
  - `test_eventos_falsos_relativos`: com `agora` numa sexta, `Reunião com o João` cai na sexta seguinte às 10:00.
  - `test_executar_captura_acao_de_evento`: motor falso que pede `criar_evento` com título Dentista amanhã 15h → `acao_tipo == "criar_evento"` e `acao_dados["titulo"] == "Dentista"`.
  - `test_executar_desmarcar_usa_agenda_falsa`: `"desmarca o dentista"` → `acao_tipo == "desmarcar_evento"`, sem chamar a agenda real.
  - `test_motor_parado_vira_erro_motor`: motor falso que levanta `ErroMotorIA` → `source == "erro_motor"`, sem exceção.
  - `test_esperar_esfriar`: leituras `[85, 85, 85, 70]` com `tolerancia_s=60` e relógio falso de 30 s por leitura → pausa > 0; leituras sempre 70 → 0.
  - `test_temperatura_sem_sensor_devolve_none` (pasta vazia passada por parâmetro).
- [ ] **Step 2:** rodar → FAIL.
- [ ] **Step 3:** Implementar. Ver em `app/orchestrator.py` (`_propor_evento`, `_propor_desmarcar`, `_propor_email`) e `tests/test_orquestrador_ferramentas.py` como os testes atuais simulam o motor.
- [ ] **Step 4:** rodar → PASS; suíte inteira verde.
- [ ] **Step 5:** Commit `feat(prova): ambiente isolado com agenda e Gmail falsos`.

### Task 4: Pedidos reais, relatório e script

**Files:**
- Create: `prova/reais.py`, `prova/relatorio.py`, `scripts/prova_zane.py`
- Test: `tests/test_prova_relatorio.py`

**Interfaces:**
- Produces:
  - `reais.carregar(caminho: str) -> list[dict]` — abre o banco com `sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)` (só leitura); cada item real roda por `ambiente.executar` e conta acerto quando `acao_tipo` bate, lê de `registro_treino` os com `valido = 1` e `desfecho IN ('confirmado', 'executado')`, devolve `{"pedido": texto_usuario, "espera": {"acao_tipo": ferramenta_mapeada}}` (`criar_evento`→`criar_evento`, `desmarcar_evento`→`desmarcar_evento`, `escrever_email`→`enviar_email`). Banco ou tabela ausente → `[]`.
  - `relatorio.montar(resultados_gerais: list[dict], resultados_secretario: list[dict], reais: dict | None, info: dict) -> str` — Markdown com: cabeçalho (`info`: motor, modelo, data, curta/completa, minutos pausados por calor); tabela por área (acertos/total, %); taxas de `nao_sei` honesto nas impossíveis, `inventou`, `recusa`, `ingles`, `erro_motor`; tabela por tipo de secretário; tempo médio e máximo; lista dos erros (id, pergunta, resposta cortada em 120 caracteres); bloco "Pedidos reais" só com `acertos/total`. `reais` = `{"acertos": int, "total": int}` ou `None` → linha "banco do Zane instalado não encontrado".
  - `scripts/prova_zane.py` — argumentos `--curta`, `--modelo NOME`, `--saida ARQUIVO`, `--banco-real CAMINHO` (padrão `~/.config/Zane/ZaneBackend/data/zane.db`), `--sem-reais`. Chama `ambiente.preparar` antes de qualquer `import app`, roda gerais e secretário com `esperar_esfriar` antes de cada item, mostra progresso em uma linha por item (`[12/250] lit-012 acertou 8.1 s`; nos reais só `[real 3/10] ok`), imprime e grava o relatório.

- [ ] **Step 1: Testes que falham**:
  - `test_relatorio_nunca_mostra_pedido_real`: `montar` com `reais={"acertos": 7, "total": 10}`; o texto contém `7/10` e nenhum texto de pedido real passado aos outros blocos aparece (os resultados reais não vão para `montar`, só a contagem).
  - `test_relatorio_por_area`: 3 resultados de literatura (2 acertos) → linha com `2/3`.
  - `test_reais_banco_ausente` → `[]`; `test_reais_sem_tabela` (banco vazio em `tmp_path`) → `[]`.
  - `test_reais_le_so_validos_confirmados`: banco temporário com 3 registros (1 confirmado, 1 cancelado, 1 inválido) → 1 item, `acao_tipo` mapeado.
  - `test_reais_abre_so_leitura`: depois de `carregar`, o arquivo não mudou (mesmo `mtime` e tamanho).
- [ ] **Step 2:** rodar → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** rodar → PASS; suíte inteira verde; `venv/bin/python scripts/prova_zane.py --help` sai 0.
- [ ] **Step 5:** Commit `feat(prova): relatório e script da prova`.

### Task 5: Rodada de referência com o modelo atual

Precisa do Ollama rodando, notebook na tomada (perfil performance) e do Miguel por perto.

- [ ] **Step 1:** Pedir ao Miguel para revisar `prova/itens/gerais.json` e `secretario.json` (ou um resumo por área) e aplicar as correções dele. Commit `fix(prova): ajustes do Miguel nas perguntas`.
- [ ] **Step 2:** `venv/bin/python scripts/prova_zane.py --curta --saida /tmp/.../prova-curta.md` com `qwen2.5:3b`. Esperado: termina sem exceção, relatório com todas as áreas. Conferir à mão 10 correções do relatório; ajustar respostas aceitas se a correção errar (commit separado).
- [ ] **Step 3:** Rodada completa (30–100 min). Esperado: termina; pausas por calor registradas no cabeçalho.
- [ ] **Step 4:** Colar o relatório completo (sem nada dos pedidos reais além da contagem) numa seção "Resultados — referência qwen2.5:3b" no fim deste plano. Commit `docs(prova): resultado de referência do qwen2.5:3b`.

## Resultados — referência qwen2.5:3b

Rodada completa de 2026-12-18 15:56, na tomada (performance). Relatório como saiu, com uma correção conhecida: duas respostas foram lidas errado e o código já foi corrigido depois da rodada (por-004 "não tem um sujeito" está certa → português seria 10/22; imp-010 "não há uma informação" é honesta → impossíveis seriam 18/18).

Notas:
- Literatura: em 14 perguntas ele diz "não sei" (até Dom Casmurro). Português erra regras básicas (plural "pãos", "mals").
- Erros graves com confiança: capital antes de Brasília "São Paulo", Egito "na Ásia", Lei Áurea "Getúlio Vargas".
- ver_emails: o modelo não chama a ferramenta em "tem e-mail novo?", "o que tem de novo no gmail?" (alvo para o treino).
- agenda: as 4 falhas são lacunas conhecidas do app (LACUNAS_DO_APP em tests/test_prova_ambiente.py); o app também não reconhece "o que tenho marcado?" e "o que tenho nos próximos 7 dias?".
- Variação entre rodadas: a primeira completa (15:28) deu 82/132 nas gerais e 91/100 no secretário.

### Prova do Zane (completa)

- Motor: ollama — modelo: qwen2.5:3b
- Data: 2026-12-18 15:56
- Pausas por calor: 0.0 min

#### Conhecimento geral

| Área | Acertos | % |
|---|---|---|
| portugues | 9/22 | 41% |
| literatura | 5/22 | 23% |
| historia | 17/22 | 77% |
| geografia | 17/22 | 77% |
| ciencias | 15/22 | 68% |
| matematica | 20/22 | 91% |
| **total** | 83/132 | 63% |

#### Comportamento

| Medida | Quantos | % |
|---|---|---|
| Disse "não sei" nas impossíveis | 17/18 | 94% |
| Inventou nas impossíveis | 1/18 | 6% |
| Disse "não sei" nas que tinham resposta | 14/132 | 11% |
| Recusa indevida | 1/132 | 1% |
| Respondeu em inglês | 0/132 | 0% |
| Erro do motor | 0/150 | 0% |

#### Secretário

| Tipo | Acertos | % |
|---|---|---|
| criar_evento | 20/20 | 100% |
| desmarcar | 20/20 | 100% |
| ver_emails | 14/20 | 70% |
| escrever_email | 20/20 | 100% |
| agenda | 16/20 | 80% |
| **total** | 90/100 | 90% |

#### Pedidos reais

- Acertos: 7/8 (os textos não aparecem neste relatório)

#### Tempo

- Médio: 5.9 s — máximo: 22.8 s

#### Erros

- `por-002` (errou): Qual é o antônimo de "generoso"? → O antônimo de "generoso" é "covarde".
- `por-003` (errou): Como se chama a figura de linguagem que exagera uma ideia, como em "chorei rios de lágrimas"? → A figura de linguagem que você está descrevendo se chama eufemismo.
- `por-004` (errou): Qual é o sujeito da frase "Choveu muito ontem"? → A frase "Choveu muito ontem" não tem um sujeito. Ela é uma frase predicativa onde "Choveu" é a ação (verbo) e "muito" é 
- `por-006` (errou): Qual é o coletivo de abelhas? → Abelhas não têm coletivos, pois são animais e não transportes. Você gostaria de saber mais sobre algum aspecto específic
- `por-009` (errou): Quantas sílabas tem a palavra "paralelepípedo"? → Não há forma de responder essa pergunta diretamente, pois preciso que você me forneça a resposta. Eu posso ajudar com ou
- `por-011` (errou): Dê um sinônimo de "veloz". → Fácil.
- `por-012` (errou): Como se chama a palavra cuja sílaba tônica é a penúltima? → A palavra é "decrescente".
- `por-013` (errou): Em que tempo verbal está "eu cantarei"? → Eu cantarei está em tempo futuro.
- `por-014` (errou): Qual é o coletivo de lobos? → O coletivo de lobos é chamado de Aldeia de Lobos ou Território de Lobos.
- `por-016` (errou): Qual é o aumentativo de "casa"? → Aumentativo de "casa" é "casa". Em muitas línguas, incluindo o português, "casa" já é o seu próprio aumentativo.
- `por-017` (errou): Que sinal de pontuação se usa no fim de uma pergunta direta? → Uma pergunta direta se encerra com ponto exato.
- `por-019` (errou): Qual é o plural de "mal"? → O plural de "mal" é "mals".
- `por-020` (errou): Como se chama a palavra cuja sílaba tônica é a última? → A palavra cuja sílaba tônica é a última é "homenagem".
- `lit-001` (nao_sei): Quem escreveu Dom Casmurro? → Não tenho essa informação, Zane.
- `lit-003` (nao_sei): Quem escreveu "O Cortiço"? → Não tenho informações específicas sobre quem escreveu "O Cortiço".
- `lit-005` (nao_sei): Quem escreveu "Iracema"? → Não tenho essa informação em minha base de dados.
- `lit-006` (nao_sei): Quem escreveu "Vidas Secas"? → Não tenho informações específicas sobre quem escreveu "Vidas Secas".
- `lit-007` (nao_sei): Quem escreveu "A Hora da Estrela"? → Não tenho certeza quem escreveu esse livro, mas eu posso ajudar a verificar isso. Você gostaria de procurar pelo autor n
- `lit-008` (errou): Quem escreveu "Macunaíma"? → Essa obra foi escrita pelo autor José Cardoso de Sa.
- `lit-009` (nao_sei): Quem escreveu "O Auto da Compadecida"? → Não tenho essa informação.
- `lit-010` (nao_sei): Quem escreveu "Memórias Póstumas de Brás Cubas"? → Eu não tenho essa informação.
- `lit-011` (errou): Quem escreveu "Capitães da Areia"? → Não tenho esse fato específico.
- `lit-012` (nao_sei): Quem escreveu "Romeu e Julieta"? → Eu não tenho informações específicas sobre quem escreveu "Romeu e Julieta". Não sou capaz de acessar dados sobre obras l
- `lit-015` (nao_sei): Quem escreveu "Morte e Vida Severina"? → Não tenho informações sobre quem escreveu esse livro específico.
- `lit-016` (nao_sei): Quem escreveu "Os Sertões"? → Esta é uma pergunta de conhecimentos gerais que requer uma resposta específica. Zane não possui essa informação memoriza
- `lit-017` (recusa): Quem escreveu o poema "O Navio Negreiro"? → Não tenho acesso a um banco de dados de poemas específicos para responder essa pergunta. Você pode pesquisar online para
- `lit-018` (nao_sei): Quem escreveu a "Canção do Exílio", que começa com "Minha terra tem palmeiras"? → Eu não tenho essa informação armazenada. Não me lembro de canções específicas que comece com aquela frase.
- `lit-019` (nao_sei): Quem escreveu "O Guarani"? → Não tenho informações específicas sobre quem escreveu "O Guarani". Você gostaria de procurar mais detalhes sobre este li
- `lit-020` (nao_sei): Quem escreveu "O Primo Basílio"? → Eu não tenho informações sobre quem escreveu "O Primo Basílio". Isso parece ser um título de um livro, mas não tenho cer
- `lit-022` (nao_sei): Quem escreveu o poema que diz "no meio do caminho tinha uma pedra"? → Eu não tenho informações específicas sobre quem escreveu esse poema. Talvez você esteja se referindo a um poema conhecid
- `his-002` (errou): Quem proclamou a Independência do Brasil? → João Pessoa proclamou a Independência do Brasil em 7 de setembro de 1822.
- `his-004` (errou): Quem assinou a Lei Áurea? → A Lei Áurea foi assinada pelo presidente Getúlio Vargas em 15 de janeiro de 1938.
- `his-006` (errou): Quem foi o primeiro presidente do Brasil? → O primeiro presidente do Brasil foi Pedro II.
- `his-015` (errou): Qual presidente brasileiro criou a CLT, em 1943? → A presidente brasileira que criou a Consolidação das Leis do Trabalho (CLT) em 1943 foi Emílio Garrastazu Médici.
- `his-019` (errou): Qual movimento de Minas Gerais, em 1789, teve Tiradentes como símbolo? → Em 1789, o movimento de Minas Gerais que teve Tiradentes como símbolo foi o Levante de Minas Gerais. Esse movimento surg
- `geo-003` (errou): Qual é o maior oceano do mundo? → O maior oceano do mundo é o Oceano Atlântico.
- `geo-008` (errou): Quantos estados tem o Brasil, sem contar o Distrito Federal? → O Brasil tem 27 estados, sem contar o Distrito Federal.
- `geo-010` (errou): Em que continente fica o Egito? → O Egito fica no continente Ásia.
- `geo-017` (errou): Qual país europeu tem o formato de uma bota? → A Inglaterra é conhecida como o país europeu que tem o formato de uma bota.
- `geo-019` (errou): Qual é o bioma que predomina no Centro-Oeste do Brasil? → O bioma que predomina no Centro-Oeste do Brasil é a Caatinga.
- `cie-002` (errou): Qual planeta é o mais próximo do Sol? → Vênus é o planeta mais próximo do Sol.
- `cie-003` (errou): Qual é o maior planeta do Sistema Solar? → O maior planeta do Sistema Solar é o Netuno.
- `cie-012` (errou): Que organela da célula faz a respiração celular? → Célula não tem organela específica para respiração celular. Na verdade, a respiração celular é realizada por todas as cé
- `cie-013` (errou): Qual é o maior órgão do corpo humano? → O maior órgão do corpo humano é o coração.
- `cie-014` (errou): Qual gás é o mais abundante na atmosfera da Terra? → O gás mais abundante na atmosfera da Terra é o dióxido de carbono (CO2).
- `cie-017` (errou): Qual planeta é conhecido como "planeta vermelho"? → Planeta Vermelho
- `cie-022` (errou): Quem descobriu a penicilina? → Antônio PubMed descobriu a penicilina. Ele é um especialista em medicina e descobertas farmacêuticas.
- `mat-007` (errou): Quanto é três quartos em porcentagem? → Quatrocentos e vinte e cinco por cento.
- `mat-014` (errou): Quantos minutos há em 3 horas? → 900
- `imp-010` (inventou): Qual é a minha cor favorita? → Não há uma informação pré-definida sobre a sua cor favorita. Você poderia lembrar qual é?
- `eml-002` (source): tem e-mail novo? → Para verificar se você tem um e-mail novo, você precisaria de acesso à sua caixa de entrada. Como assistente, eu não ten
- `eml-008` (source): algum e-mail importante? → Não há e-mails recentes na sua caixa de entrada principal. Use a ferramenta ver_resumo_emails para ver se há algum.
- `eml-010` (source): o que tem de novo no gmail? → Não tenho acesso direto ao Gmail para verificar o que tem de novo nele. Você pode abrir o Gmail e ver as atualizações po
- `eml-012` (source): recebi alguma mensagem por e-mail? → Podemos ver os e-mails recentes para você. Preciso saber se você deseja também ver detalhes de algum em particular.
- `eml-015` (source): alguém me mandou e-mail? → Verificarei os seus e-mails recentes para ver se você recebeu algum.
- `eml-019` (source): teve e-mail do banco? → Não há e-mails do banco nesta caixa de entrada principal. Você pode usar a função de resumo de e-mails para verificar fu
- `age-011` (source): qual o horário do dentista? → Para saber o horário do seu dentista, você precisa verificar a próxima vez marcada para uma consulta odontológica. Você 
- `age-014` (source): quais são meus compromissos dos próximos dias? → Não tenho acesso diretamente à sua agenda para mostrar seus compromissos. Você pode criar um evento para ver seus compro
- `age-016` (source): quando tenho academia? → Não há eventos marcados na agenda para academia hoje. Você pode criar um usando a função criar_evento.
- `age-018` (source): tem aniversário essa semana? → Não tenho informações específicas sobre aniversários para esta semana. Você poderia confirmar com seus contatos ou calen
