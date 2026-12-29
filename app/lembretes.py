"""
Lembretes e tarefas, guardados só no banco local.

Uma tarefa é um lembrete sem data. Tudo é por código, sem o modelo: ele erra
datas e, pior, diz que vai lembrar sem ter guardado nada. O aviso na tela é do
app desktop, que pergunta por para_avisar() e confirma com marcar_avisado().
"""
import re
from datetime import date, datetime, timedelta

from app import busca_evento, ferramentas, google_agenda, lembrete_antes
from app import lembrete_texto as lt
from app.database import get_connection
from app.i18n import locale_atual, t
from app.relogio import agora_utc

MAX_TEXTO = 300
MAX_LINHAS = 30
MAX_OPCOES = 5


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS lembretes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                texto TEXT NOT NULL,
                quando REAL,                    -- epoch UTC em segundos; NULL = tarefa sem data
                tem_hora INTEGER NOT NULL DEFAULT 0,
                avisar INTEGER NOT NULL DEFAULT 1,
                repete TEXT,                    -- dia | uteis | semana:0,2 | mes:5 | cada:120 | cada:120:480-1200 (minutos)
                hora TEXT,                      -- HH:MM local da repetição (adiar um aviso não muda a rotina)
                situacao TEXT NOT NULL DEFAULT 'aberto',  -- aberto|feito|apagado
                avisado_em TEXT,                -- UTC
                criado_em TEXT NOT NULL,        -- UTC
                atualizado_em TEXT NOT NULL     -- UTC
            )
        """)
        # "30 minutos antes do dentista": o compromisso que o lembrete acompanha.
        existentes = {c["name"] for c in conn.execute("PRAGMA table_info(lembretes)")}
        for coluna in ("evento_id TEXT", "evento_inicio REAL", "falta_s INTEGER"):
            if coluna.split()[0] not in existentes:
                conn.execute(f"ALTER TABLE lembretes ADD COLUMN {coluna}")
        conn.commit()


def _local(epoch: float, agora: datetime) -> datetime:
    """No fuso da pessoa, que vem de `agora`."""
    ingenuo = datetime.fromtimestamp(epoch, agora.tzinfo).replace(tzinfo=None)
    certo = lt.no_fuso(ingenuo, agora)
    return certo if certo.timestamp() == epoch else datetime.fromtimestamp(epoch).astimezone()


def _publico(linha, agora: datetime) -> dict:
    momento = _local(linha["quando"], agora) if linha["quando"] is not None else None
    return {"id": linha["id"], "texto": linha["texto"], "quando": momento.isoformat() if momento else None,
            "tem_hora": bool(linha["tem_hora"]), "repete": linha["repete"], "situacao": linha["situacao"],
            "atrasado": momento is not None and _atrasado(momento, bool(linha["tem_hora"]), agora),
            "descricao": _quando_por_extenso(momento, bool(linha["tem_hora"]), linha["repete"], agora) if momento else ""}


def _atrasado(momento: datetime, tem_hora: bool, agora: datetime) -> bool:
    """O que é só "para hoje" não está atrasado antes de o dia acabar."""
    return momento <= agora if tem_hora else momento.date() < agora.date()


def _repeticao_por_extenso(repete: str) -> str:
    tipo, _, valor = repete.partition(":")
    if tipo == "semana":
        nomes = ferramentas._DIAS[locale_atual()]["curto"]
        return t("lembrete_semanal", dias=", ".join(nomes[int(d)] for d in valor.split(",")))
    if tipo == "mes":
        return t("lembrete_mensal", dia=valor)
    if tipo == "cada":
        passo, _, janela = valor.partition(":")
        n = int(passo)
        un, n = ("dias", n // 1440) if n % 1440 == 0 else ("horas", n // 60) if n % 60 == 0 else ("minutos", n)
        texto = t(f"lembrete_cada_{un}" + ("_um" if n == 1 else ""), n=n)
        if janela:
            de, ate = (datetime.min + timedelta(minutes=int(x)) for x in janela.split("-"))
            texto += t("lembrete_janela", de=ferramentas.hora(de, locale_atual()), ate=ferramentas.hora(ate, locale_atual()))
        return texto
    return t("lembrete_uteis" if tipo == "uteis" else "lembrete_dia_todo")


def _quando_por_extenso(momento: datetime, tem_hora: bool, repete: str | None, agora: datetime) -> str:
    locale = locale_atual()
    falta = (momento.date() - agora.date()).days
    relativo = {0: "hoje", 1: "amanhã"} if locale == "pt-BR" else {0: "today", 1: "tomorrow"}
    dia = relativo.get(falta) or ferramentas.dia_por_extenso(momento, locale)
    if falta > 300:
        dia += f"/{momento.year}"
    if tem_hora:
        dia += f" {t('lembrete_as')} {ferramentas.hora(momento, locale)}"
    return f"{dia} ({_repeticao_por_extenso(repete)})" if repete else dia


def _uma(conn, lembrete_id: int):
    return conn.execute("SELECT * FROM lembretes WHERE id = ? AND situacao = 'aberto'", (lembrete_id,)).fetchone()


def _mudar(lembrete_id: int, agora: datetime, **campos) -> dict | None:
    """Muda um lembrete em aberto e devolve como ficou. None se ele não existe mais."""
    init_table()
    campos["atualizado_em"] = agora_utc().isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            f"UPDATE lembretes SET {', '.join(f'{c} = ?' for c in campos)} WHERE id = ? AND situacao = 'aberto'",
            (*campos.values(), lembrete_id))
        conn.commit()
        if cur.rowcount != 1:
            return None
        return _publico(conn.execute("SELECT * FROM lembretes WHERE id = ?", (lembrete_id,)).fetchone(), agora)


def criar(texto: str, q: lt.Quando, agora: datetime) -> dict:
    init_table()
    criado = agora_utc().isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO lembretes (texto, quando, tem_hora, avisar, repete, hora, criado_em, atualizado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (texto[:MAX_TEXTO], q.momento.timestamp() if q.momento else None, int(q.tem_hora), int(q.avisar), q.repete,
             q.momento.strftime("%H:%M") if q.repete else None, criado, criado))
        conn.commit()
        return _publico(_uma(conn, cur.lastrowid), agora)


def _seguinte(linha, atual: datetime, depois_de: datetime) -> datetime:
    if linha["repete"].startswith("cada:"):
        return lt.proxima_do_intervalo(linha["repete"], atual, depois_de)
    return lt.proxima(linha["repete"], datetime.strptime(linha["hora"], "%H:%M").time(), depois_de)


def concluir(lembrete_id: int, agora: datetime) -> dict | None:
    """Um lembrete que se repete volta para a próxima vez; os outros saem da lista."""
    init_table()
    with get_connection() as conn:
        linha = _uma(conn, lembrete_id)
    if linha is None:
        return None
    if not linha["repete"]:
        return _mudar(lembrete_id, agora, situacao="feito")
    # Concluído antes da hora, o de hoje conta como feito: vale o seguinte.
    depois = max(agora, _local(linha["quando"], agora))
    momento = _seguinte(linha, _local(linha["quando"], agora), depois)
    return _mudar(lembrete_id, agora, quando=momento.timestamp(), avisado_em=None, avisar=1)


def apagar(lembrete_id: int, agora: datetime | None = None) -> dict | None:
    return _mudar(lembrete_id, agora or datetime.now().astimezone(), situacao="apagado")


def adiar(lembrete_id: int, momento: datetime, tem_hora: bool, agora: datetime) -> dict | None:
    # A pessoa escolheu a hora: o lembrete deixa de acompanhar o compromisso.
    return _mudar(lembrete_id, agora, quando=momento.timestamp(), tem_hora=int(tem_hora), avisado_em=None,
                  avisar=int(momento > agora), evento_id=None)


def acompanhar_agenda(agora: datetime) -> None:
    """O compromisso mudou de horário? O lembrete vai junto. Cancelado, o lembrete fica e diz isso."""
    init_table()
    with get_connection() as conn:
        linhas = conn.execute("SELECT * FROM lembretes WHERE situacao = 'aberto' AND evento_id IS NOT NULL "
                              "AND avisado_em IS NULL").fetchall()
    for linha in linhas:
        evento = google_agenda.ler_evento(linha["evento_id"], agora)
        if evento is None:
            _mudar(linha["id"], agora, evento_id=None, texto=(linha["texto"][:MAX_TEXTO - 40] + t("lembrete_evento_cancelado")))
        elif evento["inicio"].timestamp() != linha["evento_inicio"]:
            momento = lembrete_antes.momento(evento, timedelta(seconds=linha["falta_s"]), agora)
            if momento <= agora < evento["inicio"]:
                momento = agora  # antecipado para daqui a pouco: avisa já
            _mudar(linha["id"], agora, quando=momento.timestamp(), evento_inicio=evento["inicio"].timestamp())


def mudar_rotina(lembrete_id: int, hora_de: datetime, agora: datetime) -> dict | None:
    """Troca o horário de um lembrete que se repete, sem mexer nos dias."""
    init_table()
    with get_connection() as conn:
        linha = _uma(conn, lembrete_id)
    if linha is None or not linha["repete"]:
        return None
    hora = hora_de.time().replace(second=0, microsecond=0, tzinfo=None)
    repete = "dia" if linha["repete"].startswith("cada:") else linha["repete"]  # no intervalo, muda a próxima vez
    return _mudar(lembrete_id, agora, quando=lt.proxima(repete, hora, agora).timestamp(), tem_hora=1,
                  hora=hora.strftime("%H:%M"), avisado_em=None, avisar=1)


def _adiantar_repeticoes(agora: datetime) -> None:
    """Uma rotina que passou várias vezes com o PC desligado avisa uma vez só, pela mais recente."""
    with get_connection() as conn:
        linhas = conn.execute("SELECT * FROM lembretes WHERE situacao = 'aberto' AND repete IS NOT NULL AND quando <= ?",
                              (agora.timestamp(),)).fetchall()
    for linha in linhas:
        atual = ultima = _local(linha["quando"], agora)
        while (seguinte := _seguinte(linha, ultima, ultima)) <= agora:
            ultima = seguinte
        if ultima != atual:
            _mudar(linha["id"], agora, quando=ultima.timestamp(), avisado_em=None, avisar=1)


def abertos(agora: datetime) -> list[dict]:
    init_table()
    _adiantar_repeticoes(agora)
    with get_connection() as conn:
        linhas = conn.execute("SELECT * FROM lembretes WHERE situacao = 'aberto' ORDER BY quando IS NULL, quando, id").fetchall()
    return [_publico(l, agora) for l in linhas]


def para_avisar(agora: datetime) -> list[dict]:
    init_table()
    _adiantar_repeticoes(agora)
    with get_connection() as conn:
        linhas = conn.execute(
            "SELECT * FROM lembretes WHERE situacao = 'aberto' AND avisar = 1 AND avisado_em IS NULL AND quando <= ? "
            "ORDER BY quando, id", (agora.timestamp(),)).fetchall()
    return [_publico(l, agora) for l in linhas]


def marcar_avisado(lembrete_id: int, quando: str) -> bool:
    init_table()
    try:
        epoch = datetime.fromisoformat(quando).timestamp()
    except ValueError:
        return False
    with get_connection() as conn:
        cur = conn.execute("UPDATE lembretes SET avisado_em = ? WHERE id = ? AND quando = ? AND avisado_em IS NULL",
                           (agora_utc().isoformat(), lembrete_id, epoch))
        conn.commit()
        return cur.rowcount == 1


# ---------- texto ----------

def _linha(l: dict) -> str:
    return f"• {l['descricao']}: {l['texto']}" if l["descricao"] else f"• {l['texto']}"


def _momento(l: dict) -> datetime | None:
    return datetime.fromisoformat(l["quando"]) if l["quando"] else None


def _lista(itens: list[dict], agora: datetime) -> str:
    grupos = {"lembretes_atrasados": [], "lembretes_hoje": [], "lembretes_proximos": [], "lembretes_sem_data": []}
    for l in itens[:MAX_LINHAS]:
        momento = _momento(l)
        chave = ("lembretes_sem_data" if momento is None else "lembretes_atrasados" if l["atrasado"]
                 else "lembretes_hoje" if momento.date() == agora.date() else "lembretes_proximos")
        grupos[chave].append(_linha(l))
    blocos = ["\n".join([t(chave) + ":", *linhas]) for chave, linhas in grupos.items() if linhas]
    if len(itens) > MAX_LINHAS:
        blocos.append(t("desmarcar_mais_opcoes", qtd=len(itens) - MAX_LINHAS))
    return "\n\n".join(blocos)


def _nos_dias(itens: list[dict], dias: list[date], agora: datetime) -> list[dict]:
    """Os daqueles dias; se hoje está entre eles, os atrasados também."""
    return [l for l in itens if (m := _momento(l)) and (m.date() in dias or (l["atrasado"] and agora.date() in dias))]


def do_periodo(dias: list[date], agora: datetime) -> str:
    """Bloco para juntar à agenda e ao resumo da manhã; vazio se não há nada."""
    itens = _nos_dias(abertos(agora), dias, agora)
    return "\n".join([t("lembretes_do_periodo"), *(_linha(l) for l in itens[:MAX_LINHAS])]) if itens else ""


# ---------- chat ----------

_OI = r"^(?:(?:zane|por favor|ei|oi|ok|please|hey)[,!]? +)*"
_ITEM = r"(?:lembretes?|tarefas?|reminders?|tasks?)"
_PEDE = r"(?:(?:voce )?(?:pode|poderia|consegue)(?: por favor)? |quero que (?:voce )?|preciso que (?:voce )?|can you |could you )?"
_PERGUNTA = re.compile(r"(?:o que|oque|que (?:dia|horas?)|qua(?:l|is)|quem|quando|onde|como|por ?que|porque|quant[oa]s?|se|"
                       r"what|who|when|where|how|why|which|if)\b")
_INFINITIVO = re.compile(r"(?:me |se |nao )?[a-z]+(?:ar|er|ir|por)(?:-\w+)?\b")

_LEMBRA = re.compile(_OI + _PEDE + r"(?:me (?:lembr(?:a|e|ar)|relembr(?:a|e|ar))|lembr(?:a|e)-me|(?:(?:eu )?preciso (?:me )?)?lembrar(?= d[eoa] )|"
                     r"nao (?:me )?deix[ae] (?:eu )?(?:me )?esquecer|nao (?:se )?esquec[ea] de me (?:lembrar|avisar)|remind me)\b[ ,:]*")
_AVISA = re.compile(_OI + _PEDE + r"(?:me avis(?:a|e|ar)|avis(?:a|e)-me)\b[ ,:]*")
# "Daqui 2 horas me lembra de sair": o quando veio antes.
_QUANDO_ANTES = re.compile(r"^(?P<antes>.{3,60}?),? (?:voce )?(?P<pede>me (?:lembr(?:a|e|ar)|avis(?:a|e|ar)|acord(?:a|e)|cham(?:a|e))|remind me)\b ?")
_CHAMA = re.compile(_OI + _PEDE + r"me (?P<verbo>acord|cham|despert)(?:a|e|ar)\b ?")
_ALARME = re.compile(_OI + _PEDE + r"(?:(?:poe|ponha|colo(?:ca|que|car)|bot[ae]|cri(?:a|e|ar)|lig(?:a|ue|ar)|ativ(?:a|e|ar)|program(?:a|e|ar)|faz|set|marc(?:a|ar)|marque) "
                     r"(?:um |uma |o |a |an? )?)?(?P<nome>alarme|timer|despertador|temporizador|alarm)\b ?")
_CRIA = re.compile(_OI + _PEDE + r"(?:(?:cri(?:a|e|ar)|faz|faca|poe|ponha|colo(?:ca|que)|bot[ae]|adicion(?:a|e|ar)|anot(?:a|e|ar)|"
                   r"marc(?:a|ar)|marque|nov[oa]|add|create|new) )(?:um |uma |o |a |an? )?(?:nov[oa] |new )?"
                   r"(?P<item>lembrete|tarefa|reminder|task)\b(?P<sep> ?[:,-] ?| )?")
_ANOTA = re.compile(_OI + r"anot(?:a|e)(?: ai)?(?: ?: ?| (?=que (?:eu )?(?:preciso|tenho que|tenho de)\b))")
_ITEM_DIRETO = re.compile(_OI + r"(?:lembrete|tarefa|reminder|task) ?: ?")
_NA_LISTA = re.compile(_OI + _PEDE + r"(?:adicion(?:a|e|ar)|poe|ponha|colo(?:ca|que|car)|bot[ae]|anot(?:a|e|ar)|inclu(?:i|a|ir)|add) "
                       r"(?P<oque>.+?) (?:n?a|nas|to) (?:minhas? |my )?(?:lista(?: de (?:tarefas|afazeres|pendencias))?|tarefas|"
                       r"(?:to-?do |task )?list|tasks)(?! d[eoa]s? )(?P<resto>(?: .*)?)$")

_NA_LISTA_ANTES = re.compile(_OI + _PEDE + r"(?:adicion(?:a|e|ar)|poe|ponha|colo(?:ca|que|car)|bot[ae]|anot(?:a|e|ar)|inclu(?:i|a|ir)) "
                             r"(?:n?a|nas) (?:minhas? )?(?:lista de (?:tarefas|afazeres|pendencias)|tarefas)(?: ?: ?| )(?=\S)")

_FEITO_COMO = re.compile(_OI + _PEDE + rf"(?:marc(?:a|ar)|marque|colo(?:ca|que)|mark) (?:(?:o|a|the) )?(?:{_ITEM} )?(?P<oque>.+?) "
                         r"(?:como|as) (?:ja )?(?:feit[oa]|conclu\w+|pront[oa]|resolvid[oa]|done|complete[d]?)[.! ]*$")
_FEITO = re.compile(_OI + _PEDE + rf"(?:risc(?:a|ar)|risque|conclu(?:a|ir)|finaliz(?:a|e|ar)|complete) (?:(?:o|a|the) )?(?P<item>{_ITEM} )?(?P<oque>.+)$")
_JA_FIZ = re.compile(_OI + rf"(?:eu )?(?:ja )?(?:fiz|terminei|conclui|resolvi|acabei|i finished|i did) (?:(?:o|a|de|the) )?(?P<item>{_ITEM} )?(?P<oque>.+)$")
# "Já paguei a luz": vale se bate com "pagar a luz".
_JA_VERBO = re.compile(_OI + r"(?:eu )?(?:ja )?(?P<verbo>\w{2,}(?:ei|i)) (?:(?:o|a|os|as|para|pra|pro|com) )?(?P<oque>.+)$")
_APAGA = re.compile(_OI + _PEDE + r"(?:apag(?:a|ue|ar)|cancel(?:a|e|ar)?|remov(?:a|e|er)|exclu(?:i|a|ir)|tir(?:a|e|ar)|delet(?:a|e|ar)|desmar(?:ca|que|car)) "
                    rf"(?:(?:o|a|os|as|meus?|minhas?|esse|essa|tod[oa]s|the|my|all) )*(?P<item>{_ITEM})\b(?P<oque>.*)$")
_ADIA = re.compile(_OI + _PEDE + r"(?P<verbo>adi(?:a|e|ar)|mud(?:a|e|ar)|remarc(?:a|ar)|remarque|pass(?:a|e|ar)|troc(?:a|ar)|troque|deix(?:a|e|ar)|empurr(?:a|e|ar)|jog(?:a|ue|ar)|move|postpone|snooze) "
                   rf"(?:(?:o|a|meu|minha|the|my) )*(?P<item>{_ITEM}\b ?)?(?P<oque>.+)$")

_FALTA = re.compile(_OI + r"(?:e )?(?:o que|oque|que|what)\b.*\b(?:falta|pendentes?|pendencias?|pending|left|(?:preciso|devo|tenho que) fazer)\b")
_LISTA = re.compile(rf"\b(?:{_ITEM}|afazeres|pendencias?|pendentes?|to-?do(?: list)?)\b")
_CRIAR_OU_MEXER = re.compile(r"\b(?:cri\w+|adicion\w+|anot\w+|apag\w+|cancel\w+|exclu\w+|marc\w+|adi[aer]\w*|faz)\b")
_PALAVRAS_DA_LISTA = set(
    "o que oque quais qual quantos quantas sao tenho tem ha eu mostra mostre mostrar ver veja lista liste listar meus minhas meu minha "
    "lembrete lembretes tarefa tarefas afazeres pendencia pendencias pendente pendentes aberto aberta abertos abertas falta faltando "
    "fazer pra para hoje amanha ontem manha tarde noite semana mes fim final proximos proximas dias todos todas todo toda esta essa nessa "
    "nesta coisa coisas preciso devo algum alguma alguns algumas any agora ainda me de do da das dos no na as os a e um uma zane quero what are is my show list the reminders reminder tasks task to do "
    "have i this week today tomorrow left pending all for on ate feira que vem".split())


def _tira_ligacao(texto: str) -> str:
    """"de pagar a luz" -> "pagar a luz"; "que eu tenho que ligar" -> "ligar"."""
    forma = lt.mesma_forma(texto)
    m = re.match(r"(?:(?:de|do|da|dos|das|que|pra|para|sobre|to|that|about) )?(?:(?:eu )?(?:tenho|preciso|devo)(?: que| de)? |eu )?", forma)
    return texto[m.end():].strip(" ,:")


def _frase_do_pedido(texto: str) -> tuple[str, str] | None:
    """(o que veio depois do pedido, tipo do pedido), ou None se não é para criar."""
    forma = lt.mesma_forma(texto)
    if m := _ITEM_DIRETO.match(forma) or _ANOTA.match(forma):
        return texto[m.end():], "claro"
    if m := _LEMBRA.match(forma):
        return texto[m.end():], "lembra"
    if m := _AVISA.match(forma):
        return texto[m.end():], "avisa"
    if m := _CRIA.match(forma):
        resto = texto[m.end():]
        # "Cria uma tarefa de matemática para a turma" é um texto para o modelo escrever.
        if m.group("item") in ("tarefa", "task") and not re.search(r"[:,-]", m.group("sep") or ""):
            if resto and not _INFINITIVO.match(re.sub(r"^(?:de|para|pra|to) ", "", lt.mesma_forma(resto))):
                return None
        return resto, "claro"
    if m := _NA_LISTA_ANTES.match(forma):
        return texto[m.end():], "claro"
    if m := _NA_LISTA.match(forma):
        return texto[m.start("oque"):m.end("oque")] + texto[m.start("resto"):m.end("resto")], "claro"
    return None


def criar_da_frase(texto: str, agora: datetime) -> tuple[dict | None, str | None]:
    """Do campo do painel: "pagar a luz sexta às 10h", com ou sem "me lembra de"."""
    texto = lt.limpar(texto)
    pedido = _frase_do_pedido(texto)
    lembrete, erro, _ = _criar(pedido[0] if pedido else texto, "claro", agora)
    return lembrete, erro


def _chamar(texto: str, agora: datetime) -> dict | None:
    """"Me acorda às 6h30", "põe um timer de 10 minutos". Sem hora, não é um pedido desses."""
    forma = lt.mesma_forma(texto)
    m = _CHAMA.match(forma) or _ALARME.match(forma)
    if not m:
        return None
    resto = re.sub(r"^(?:de|com|para|pra) (?=(?:\d+|meia|uma?|duas|dois|cinco|dez|quinze|vinte|trinta) ?(?:min|h))", "daqui a ", texto[m.end():], flags=re.I)
    if lt.intervalo(resto)[1] or lt.outra_repeticao(resto):
        return None
    oque, achados = lt.separar(resto)
    nome = m.groupdict().get("nome") or m.group("verbo")
    if nome.startswith(("acord", "despert")) and "hora" in achados and "periodo" not in achados:
        g = achados["hora"].groupdict()
        if 0 < int(g.get("h") or g.get("h3") or g.get("h4") or 0) < 12:  # "me acorda às 5h50" é de manhã
            achados["periodo"] = re.match(r"(?P<periodo>manha)", "manha")
    q = lt.quando(achados, agora, mes_primeiro=locale_atual() == "en")
    if q.erro:
        return _resposta(t(q.erro))
    if not q.tem_hora:
        return None
    padrao = {"acord": "lembrete_acordar", "despert": "lembrete_acordar", "cham": "lembrete_chamar",
              "despertador": "lembrete_acordar"}.get(nome, "lembrete_alarme")
    oque = _tira_ligacao(oque)
    l = criar(oque if busca_evento.palavras(oque) else t(padrao), q, agora)
    return _resposta(_resposta_de_criado(l, q))


def _quando_no_fim(texto: str) -> str:
    """"Sexta às 15h me lembra de X" -> "me lembra de X sexta às 15h"."""
    m = _QUANDO_ANTES.match(lt.mesma_forma(texto))
    if not m:
        return texto
    antes = re.sub(r"(?i)^(?:(?:zane|oi|ei|por favor)[, ]+)+", "", texto[:m.end("antes")]).strip(" ,")
    sobra, achados = lt.separar(antes)
    if sobra or not achados:
        return texto
    return texto[m.start("pede"):].rstrip(" .!?") + " " + antes


def _criar_repetido(resto: str, repete: str, agora: datetime) -> tuple[dict | None, str | None, lt.Quando | None]:
    """De tanto em tanto tempo. Sem hora dita, a primeira vez é daqui a um intervalo."""
    texto, achados = lt.separar(resto)
    if "repete" in achados:  # "toda segunda de 2 em 2 horas"
        return None, "lembrete_repeticao", None
    q = lt.quando(achados, agora, mes_primeiro=locale_atual() == "en")
    if q.erro:
        return None, q.erro, q
    texto = _tira_ligacao(texto)
    if not texto:
        return None, "lembrete_sem_texto", q
    if q.momento is None:
        em_dias = int(repete.split(":")[1]) % 1440 == 0
        base = lt.no_fuso(datetime.combine(agora.date(), lt.HORA_SEM_HORARIO), agora) if em_dias else agora.replace(second=0, microsecond=0)
        q = lt.Quando(lt.proxima_do_intervalo(repete, base, agora), not em_dias)
    q.repete, q.avisar = repete, True
    if q.momento <= agora:
        q.momento = lt.proxima_do_intervalo(repete, q.momento, agora)
    return criar(texto, q, agora), None, q


def _antes_do_evento(resto: str, agora: datetime) -> dict | None:
    """"30 minutos antes do dentista". None = segue como um lembrete comum."""
    pedido = lembrete_antes.ler(resto)
    if pedido is None:
        return None
    ingles = locale_atual() == "en"
    if re.match(r"(?:cada|tod[oa]s?|qualquer|every|each|all)\b", lt.mesma_forma(pedido["evento"])):
        return _resposta(t("lembrete_antes_todos"))
    situacao, achados = lembrete_antes.achar(pedido, agora, ingles)
    if situacao == "varios":
        linhas = "\n".join("• " + ferramentas.descrever_evento(e, locale_atual()) for e in achados[:MAX_OPCOES])
        return _resposta(t("lembrete_antes_varios", opcoes=linhas))
    if situacao != "um":
        return None if pedido["falta"] is None else _resposta(t("lembrete_antes_nenhum"))
    (evento,) = achados
    momento = lembrete_antes.momento(evento, pedido["falta"], agora)
    descricao = ferramentas.descrever_evento(evento, locale_atual())
    if momento <= agora:
        return _resposta(t("lembrete_antes_passou", evento=descricao))
    texto = _tira_ligacao(pedido["texto"]) or evento["titulo"] or t("agenda_sem_titulo")
    l = criar(texto, lt.Quando(momento, True), agora)
    falta = lembrete_antes.PADRAO if pedido["falta"] is None else pedido["falta"]
    _mudar(l["id"], agora, evento_id=evento["id"], evento_inicio=evento["inicio"].timestamp(), falta_s=int(falta.total_seconds()))
    return _resposta(t("lembrete_antes_criado", quando=l["descricao"], texto=texto, evento=descricao))


def _criar(resto: str, tipo: str, agora: datetime) -> tuple[dict | None, str | None, lt.Quando | None]:
    """(lembrete, erro, quando). Tudo None = não era um pedido de lembrete."""
    sem_intervalo, repete, erro = lt.intervalo(resto)
    if erro:
        return None, erro, None
    if repete:
        return _criar_repetido(sem_intervalo, repete, agora)
    if m := re.match(r"que (?!horas?\b|dia (?!\d))", lt.mesma_forma(resto)):  # "que dia 12 é aniversário da Ana"
        resto = resto[m.end():]
    com_que = m is not None
    texto, achados = lt.separar(resto)
    texto = texto[2:] if achados and re.match(r"[eé] (?!um |uma )", texto.lower()) else texto
    if tipo == "lembra" and not achados:
        texto, achados = lt.separar(resto, dia_no_nome=True)
    q = lt.quando(achados, agora, mes_primeiro=locale_atual() == "en")
    forma = lt.mesma_forma(texto)
    if tipo != "claro":
        assunto = re.sub(r"^(?:de|do|da|sobre|about|of) ", "", forma)
        # "Me lembra o que é fotossíntese", "me lembra de como se faz bolo".
        if _PERGUNTA.match(assunto) or re.match(r"(?:do|da|de|daquilo) que\b", forma):
            return None, None, None
        if not achados:
            sem_ligacao = re.sub(r"^(?:de|que|pra|para|to|that) ", "", forma)
            if tipo == "avisa" or (forma and not _INFINITIVO.match(sem_ligacao) and not com_que):
                return None, None, None
    if lt.outra_repeticao(resto):
        return None, "lembrete_repeticao", q
    if q.erro:
        return None, q.erro, q
    texto = _tira_ligacao(texto)
    if not texto:
        return None, "lembrete_sem_texto", q
    return criar(texto, q, agora), None, q


def _resposta(response: str, lista: bool = False) -> dict:
    return {"response": response, "lista": lista}


def _resposta_de_criado(l: dict, q: lt.Quando) -> str:
    if q.momento is None:
        return t("lembrete_criado_sem_data", texto=l["texto"])
    if not q.avisar:
        return t("lembrete_criado_hoje", texto=l["texto"])
    if not q.tem_hora:
        return t("lembrete_criado_dia", texto=l["texto"], quando=l["descricao"], hora=ferramentas.hora(q.momento, locale_atual()))
    return t("lembrete_criado", texto=l["texto"], quando=l["descricao"])


def _achar(oque: str, agora: datetime, exato: bool) -> tuple[dict | None, dict | None]:
    """(lembrete, None) ou (None, resposta). (None, None) quando `exato` e nada bate."""
    procuradas = busca_evento.palavras(oque)
    itens = abertos(agora)
    pontos = [(len(procuradas & busca_evento.palavras(l["texto"])), l) for l in itens]
    if exato:
        achados = [l for p, l in pontos if procuradas and p == len(procuradas)]
    else:
        melhor = max((p for p, _ in pontos), default=0)
        achados = [l for p, l in pontos if melhor and p == melhor]
        if not procuradas:  # "apaga o lembrete", "apaga a tarefa de amanhã"
            achados = itens
    if len(achados) == 1:
        return achados[0], None
    if achados:
        linhas = [_linha(l) for l in achados[:MAX_OPCOES]]
        if len(achados) > MAX_OPCOES:
            linhas.append(t("desmarcar_mais_opcoes", qtd=len(achados) - MAX_OPCOES))
        return None, _resposta(t("lembrete_varios", opcoes="\n".join(linhas)), lista=True)
    return None, None if exato else _resposta(t("lembrete_nao_encontrei"))


def _concluido(l: dict, agora: datetime) -> dict:
    depois = concluir(l["id"], agora)
    if depois and depois["situacao"] == "aberto":
        return _resposta(t("lembrete_feito_repete", texto=l["texto"], quando=depois["descricao"]))
    return _resposta(t("lembrete_feito", texto=l["texto"]))


def _mexer(texto: str, forma: str, agora: datetime) -> dict | None:
    """Concluir, apagar ou adiar. Sem a palavra "lembrete" ou "tarefa", só vale se bater com um item da lista."""
    def trecho(m: re.Match) -> str:
        return texto[m.start("oque"):m.end("oque")]

    if m := _APAGA.match(forma):
        l, resposta = _achar(trecho(m), agora, exato=False)
        if l is None:
            return resposta
        apagar(l["id"], agora)
        return _resposta(t("lembrete_apagado", texto=l["texto"]))

    if m := _FEITO_COMO.match(forma) or _FEITO.match(forma) or _JA_FIZ.match(forma):
        l, resposta = _achar(trecho(m), agora, exato=not m.groupdict().get("item"))
        if l is None:
            return resposta
        return _concluido(l, agora)

    if m := _JA_VERBO.match(forma):
        raiz, procuradas = m.group("verbo")[:3], busca_evento.palavras(trecho(m))
        procuradas = procuradas - {"conta", "boleto"} or procuradas
        achados = [l for l in abertos(agora) if procuradas and procuradas <= busca_evento.palavras(l["texto"])
                   and lt.mesma_forma(l["texto"]).startswith(raiz)]
        return _concluido(achados[0], agora) if len(achados) == 1 else None

    if m := _ADIA.match(forma):
        oque, achados = lt.separar(trecho(m))
        l, resposta = _achar(oque, agora, exato=not m.group("item"))
        if l is None:
            return resposta
        q = lt.quando(achados, agora, mes_primeiro=locale_atual() == "en")
        if q.erro or q.momento is None or q.repete:
            return _resposta(t(q.erro or "lembrete_adiar_quando"))
        momento, tem_hora = q.momento, q.tem_hora
        antigo = _momento(l)
        if not {"dia", "daqui"} & achados.keys():  # "muda para as 19h": o dia continua o mesmo
            if l["repete"]:
                novo = mudar_rotina(l["id"], momento, agora)
                return _resposta(t("lembrete_adiado", texto=l["texto"], quando=novo["descricao"]))
            if antigo and antigo.date() > agora.date():
                momento = lt.no_fuso(datetime.combine(antigo.date(), momento.time().replace(tzinfo=None)), agora)
        if not tem_hora and antigo and l["tem_hora"]:  # "adia para sexta" mantém o horário
            mesmo = lt.no_fuso(datetime.combine(momento.date(), antigo.time().replace(tzinfo=None)), agora)
            if mesmo > agora:
                momento, tem_hora = mesmo, True
        novo = adiar(l["id"], momento, tem_hora, agora)
        return _resposta(t("lembrete_adiado", texto=l["texto"], quando=novo["descricao"]))
    return None


def _pede_lista(forma: str) -> bool:
    if re.match(r"(?:o que|oque|what) (?:e|is) (?:um|uma|an?)\b", forma):
        return False
    if len(forma) > 120 or _CRIAR_OU_MEXER.search(forma) or not (_LISTA.search(forma) or _FALTA.match(forma)):
        return False
    return not {p for p in re.findall(r"[a-z0-9]+", forma)
                if p not in _PALAVRAS_DA_LISTA and p not in busca_evento._DIAS and not p.isdigit()}


def responder(texto: str, agora: datetime) -> dict | None:
    """{"response", "lista"} ou None se o texto não é sobre lembretes e tarefas."""
    from app.agenda_do_dia import periodo
    texto = lt.limpar(texto)
    if not texto or len(texto) > 500:
        return None
    forma = lt.mesma_forma(texto)
    if _pede_lista(forma):
        itens = abertos(agora)
        dias = periodo(texto, agora.date(), mes_primeiro=locale_atual() == "en")
        if dias is not None:
            itens = _nos_dias(itens, dias, agora)
        vazio = "lembretes_nenhum" if dias is None else "lembretes_nenhum_periodo"
        return _resposta(_lista(itens, agora) or t(vazio), lista=True)
    if mexeu := _mexer(texto, forma, agora):
        return mexeu
    texto = _quando_no_fim(texto)
    if chamado := _chamar(texto, agora):
        return chamado
    pedido = _frase_do_pedido(texto)
    if pedido is None:
        return None
    if antes := _antes_do_evento(pedido[0], agora):
        return antes
    lembrete, erro, q = _criar(*pedido, agora)
    if erro:
        return _resposta(t(erro))
    return _resposta(_resposta_de_criado(lembrete, q)) if lembrete else None
