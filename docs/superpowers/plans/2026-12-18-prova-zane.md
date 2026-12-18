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
