# Convites por e-mail direto na agenda — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Colocar na agenda do Google, sem validação, as reuniões para que a pessoa foi convidada por e-mail.

**Architecture:** O agendador chama `convites.checar()`, que lê os e-mails novos com um marcador próprio. O anexo `.ics` é lido por `convite_ics` e o texto por `convite_texto`, os dois puros e sem rede. `convites` decide, fala com a agenda e grava o resultado, que o painel e o app desktop mostram.

**Tech Stack:** Python 3.12 (biblioteca padrão, `requests`, `tzdata`), SQLite, pytest, Electron, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-23-convites-na-agenda-design.md`

## Global Constraints

- `convites_automaticos` começa em `false` e só muda no painel; `convites_intervalo_min` é 15 (de 5 a 120).
- Gmail aberto só para leitura. O Zane nunca responde nem confirma presença.
- Do modelo só se aproveitam "sim ou não" e o título. Data e hora saem do código.
- O corpo do e-mail não é gravado nem vai para o log.
- No máximo 10 eventos automáticos por dia; até 730 dias à frente.
- Nos testes, Gmail, Agenda e modelo são sempre simulados.
- Suíte em partes simultâneas ao fim de cada task (hoje 1211 testes).

## Review Focus

1. "Amanhã às 15h" num e-mail de ontem, lido hoje → conta da data do e-mail (Task 2).
2. "Reunião de 2h na quinta", "responda em até 48h" → duração e prazo não viram horário (Task 2).
3. A internet cai no meio da checagem → nada se perde nem se repete na próxima (Task 4).
4. O Google já pôs o convite na agenda, ou a pessoa o apagou → o Zane não adiciona (Task 4).
5. Outlook com fuso "E. South America Standard Time" → hora certa (Task 1).

---

### Task 1: Ler o convite formal

**Files:** Create `app/convite_ics.py`, `tests/test_convite_ics.py`; Modify `requirements.txt` (`tzdata`)

**Produces:** `ler(ics: str, fuso_padrao: tzinfo) -> dict | None` com `metodo` ("REQUEST" ou "CANCEL"), `uid`, `sequencia`, `titulo`, `inicio`, `fim`, `dia_inteiro`, `fuso` (nome IANA ou None), `local`, `descricao`, `repeticao` (lista de linhas RRULE/EXDATE/RDATE). `None` se não é convite, está quebrado ou só altera uma ocorrência (`RECURRENCE-ID`).

- [x] Testes: Google em UTC, com linhas dobradas e texto escapado; Outlook com fuso do Windows; fuso desconhecido usa o `VTIMEZONE`; dia inteiro; `DURATION`; sem fim dura 1 h; repetição; `CANCEL`; `REPLY`, `PUBLISH`, arquivo quebrado → `None`. Rodar → FAIL.
- [x] Implementar. Rodar → PASS. Commit `feat(convites): ler convites .ics`

### Task 2: Achar dia e hora no texto

**Files:** Create `app/convite_texto.py`, `tests/test_convite_texto.py`

**Produces:** `sem_citacao(corpo: str) -> str`; `quando(texto: str, enviado: datetime, mes_primeiro: bool = False) -> tuple[datetime | None, datetime | None, str | None]` (início, fim, motivo i18n se não está claro); `parece_convite(texto: str) -> bool`; `titulo(do_modelo, assunto: str, texto: str) -> str`.

- [x] Testes de `quando`: um dia e uma hora; intervalo; "amanhã" pela data do e-mail; "quinta, 07/01" é um dia só; dia da semana que não bate com a data, duas opções, "entre 14h e 16h", outro fuso, "quinta que vem" e "às 6h" → motivo; duração e prazo ignorados; "3 da tarde", "3pm". Mais: respostas citadas cortadas; cancelamento e adiamento não são convite; título inventado cai para o assunto. Rodar → FAIL.
- [x] Implementar sobre `busca_evento.dias_no_texto(..., para_marcar=True)`. Rodar → PASS. Commit `feat(convites): achar dia e hora no texto do e-mail`

### Task 3: Gmail e Agenda

**Files:** Modify `app/gmail_imap.py`, `app/google_agenda.py`; Test `tests/test_gmail_imap.py`, `tests/test_google_agenda.py`

**Produces:**
- `gmail_imap.buscar_para_convites(desde_uid, uidvalidity, limite=30) -> dict` com `emails` do mais antigo ao mais novo (`uid`, `message_id`, `remetente`, `assunto`, `data`, `corpo`, `ics`, `principal`, `lista`, `autenticado`: True, False ou None), `ultimo_uid`, `uidvalidity`. Sem marcador, ou com outra UIDVALIDITY, só devolve o UID atual, sem e-mails.
- `google_agenda.importar_evento(evento, ical_uid) -> dict`, `alterar_evento(evento_id, evento) -> None`, `existe_ical(ical_uid) -> bool` (conta os apagados).

- [x] Testes de cada função, com os falsos que já existem. Rodar → FAIL.
- [x] Implementar. Rodar → PASS. Commit `feat(convites): leitura do Gmail e importação na agenda`

### Task 4: Decidir, gravar e desfazer

**Files:** Create `app/convites.py`, `tests/test_convites.py`; Modify `app/config.py`, `app/orchestrator.py` (`CHAVES_SO_PELA_TELA`), `app/i18n.py`, `app/agendador.py`

**Produces:** `checar(agora=None) -> int`; `recentes() -> list[dict]`; `desfazer(convite_id: int) -> dict | None`. Tabela `convites`; situações `adicionado`, `nao_adicionado`, `remarcado`, `cancelado`, `desfeito`.

- [x] Testes: formal adicionado sem chamar o modelo; já existente ignorado; remarcar e cancelar só o que o Zane criou; texto claro adicionado; lista, remetente falso e aba errada ignorados; modelo diz não; dia ou hora faltando vira `nao_adicionado`; duplicado no mesmo horário; limite de 10; desfeito não volta; queda da agenda ou do motor não avança o marcador; recusa definitiva desiste em 3 tentativas; ligar a opção recomeça o marcador; o chat não muda a opção; intervalo respeitado; falha não impede o resumo. Rodar → FAIL.
- [x] Implementar. Suíte → PASS. Commit `feat(convites): adicionar reuniões à agenda sem validação`

### Task 5: Painel, aviso e documentação

**Files:** Modify `app/main.py` (`GET /convites`, `POST /convites/{id}/desfazer`), `app/static/index.html`, `desktop/main.js`, `desktop/aviso-resumo.js`, `docs/funcionalidades.md`, `docs/google-agenda.md`; Test `tests/test_convites.py`, `desktop/test/aviso-resumo.test.js`

**Produces:** `avisosDeConvites(convites, jaAvisados: Set, iniciadoEm: Date) -> {title, body}[]`.

- [x] Testes: rotas exigem a chave, desfazer apaga o evento e dá 404 para id desconhecido; aviso só do que é novo, uma vez por mudança. Rodar → FAIL.
- [x] Implementar, com textos do e-mail sempre por `textContent`. Python e Node → PASS. Conferir o cartão no navegador. Commit `feat(convites): cartão no painel e aviso na área de trabalho`

### Task 6: Prova com o modelo real

**Files:** Create `prova/itens/convites.json` (40 e-mails inventados: 20 convites claros, 20 que não devem entrar), `scripts/prova_convites.py`

- [x] Rodar com o `qwen3:4b-instruct`. Passa com nenhum evento em data ou hora errada, no máximo 1 indevido e pelo menos 16 dos 20 convites. Se não passar depois dos ajustes, o texto sai desta versão.
- [x] Anotar o resultado aqui e commitar.
- [ ] Miguel testa com um convite de verdade.

## Resultado

Prova de 23/12/2026 com o `qwen3:4b-instruct` (40 e-mails inventados, na
tomada): **PASSOU**. 19/20 convites claros adicionados, nenhuma data ou hora
errada, 1 evento indevido, uns 5 s por e-mail.

- Não adicionado (`sim-14`): "quarta-feira, 30/12, 10h às 11h30 … Me confirma
  até sexta?" tem dois dias, então vira aviso no painel.
- Indevido (`nao-20`): "amanhã às 15h estarei em reunião com a minha equipe". O
  modelo entendeu como convite.

Os e-mails foram escritos por quem fez o código; e-mails de verdade podem dar
resultado pior. A importação de convites formais foi testada só com a Agenda
simulada.
