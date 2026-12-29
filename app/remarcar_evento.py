"""
Remarcar um evento que já está na agenda ("passa o dentista de amanhã para sexta às 15h").

Como no desmarcar, é tudo por código: ler() separa o pedido em evento e novo
horário, achar() procura o evento e novo_horario() calcula para quando ele vai.
Nada muda aqui: quem chama mostra "de → para" e pede confirmação.
"""
import re
from datetime import date, datetime, timedelta

from app import busca_evento, ferramentas, repeticao

_ABERTURA = (r"^\W*(?:(?:zane|oi|ola|por favor|pfv?|pode|poderia|voce|consegue|da (?:para|pra)|vamos|quero|queria|preciso|"
             r"tenho que|please|can you|could you)\W+)*")
# Só servem para remarcar.
_CLAROS = r"(?:remarc(?:a|ar|que)|reagend(?:a|ar|e)|adi(?:a|ar|e)|antecip(?:a|ar|e)|reschedule|postpone)"
# Servem para muita coisa: só valem com um novo dia ou hora e um evento que exista.
_COMUNS = r"(?:mud(?:a|ar|e)|pass(?:a|ar|e)|mov(?:a|er|e)|transf(?:ere|erir|ira)|troc(?:a|ar|que)|jog(?:a|ar|ue)|move|change)"
# "empurra o dentista meia hora": aceita só o quanto, mas precisa de um evento que exista.
_DESLOCAM = r"(?:empurr(?:a|ar|e)|atras(?:a|ar|e)|adiant(?:a|ar|e))"
_PEDIDO = re.compile(_ABERTURA + rf"(?:(?P<claro>{_CLAROS})|(?P<desloca>{_DESLOCAM})|{_COMUNS})\b\s*(?P<resto>.+)$", re.S)
# "o dentista mudou para sexta": a pessoa conta a mudança.
_RELATO = re.compile(
    r"^\W*(?:zane\W+)?(?P<evento>(?:o|a|meu|minha|the|my) [^,.:;?]{2,60}?) (?:(?:foi|ficou|was) )?"
    r"(?:mudou|passou|(?:remarcad|reagendad|adiad|antecipad|transferid|mudad)[oa]|moved|rescheduled|postponed) "
    r"(?P<destino>(?:para|pra|pro|to) .+)$", re.S)
# "o dentista agora é às 16h", "a reunião ficou para sexta".
_RELATO_AGORA = re.compile(
    r"^\W*(?:zane\W+)?(?P<evento>(?:o|a|meu|minha) [^,.:;?]{2,60}?) (?:agora (?:e|vai ser|ficou|sera)|ficou|vai ser agora) "
    r"(?P<destino>(?:para|pra|pro|as|ao|na|no|dia|hoje|amanha|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b.+)$", re.S)
_PARA = re.compile(r"\b(?:para|pra|pro|to)\b")

_N = r"(\d{1,3}|uma?|dois|duas|tres|quatro|cinco|one|two|three|an?|meia|half an?)"
_DURACAO = re.compile(rf"\b(?:(?:em|por|in|by|mais) )?{_N} (minutos?|min|horas?|h|dias?|semanas?|minutes?|hours?|days?|weeks?)\b\W*$")
_VALOR = {"um": 1, "uma": 1, "one": 1, "a": 1, "an": 1, "dois": 2, "duas": 2, "two": 2, "tres": 3, "three": 3,
          "quatro": 4, "cinco": 5, "meia": 0.5, "half a": 0.5, "half an": 0.5}
_HORA = re.compile(
    r"\b(?P<h>\d{1,2})(?::(?P<m>\d{2})|\s*h(?:oras?)?\s*(?P<m2>[0-5]\d)?\b|(?=\s*(?:am|pm)\b)|(?= d[ae] (?:tarde|noite|manha|madrugada)))"
    r"|\b(?:as|at) (?P<h2>\d{1,2})\b(?!\s*[/:h]| de)"
    r"|\b(?P<meio>meio[- ]dia|noon)\b")
_SEMANA_SEM_DIA = re.compile(r"\b(?:semana que vem|proxima semana|next week)\b")
_DIA_SEGUINTE = re.compile(r"\b(?:dia seguinte|outro dia|next day)\b")


def _tem_quando(texto: str) -> bool:
    return bool(busca_evento.dias_no_texto(texto, date(2026, 1, 1)) or _HORA.search(texto)
                or _SEMANA_SEM_DIA.search(texto) or _DIA_SEGUINTE.search(texto))


def ler(texto: str) -> dict | None:
    """{evento, destino, desloca, claro} ou None se o pedido não é para remarcar.

    `evento` é o pedaço que diz qual é; `destino`, o que diz para quando; `desloca`,
    um timedelta ("adia 1 hora"). Sem destino nem desloca, falta perguntar para quando."""
    if ferramentas.enderecos_em(texto):
        return None
    norm = re.sub(r"\bpra([so])\b", lambda m: "para a" + m[1] if m[1] == "s" else "para o", " ".join(busca_evento.normal(texto).split()))
    relato = _RELATO.match(norm) or _RELATO_AGORA.match(norm)
    if relato and _tem_quando(relato["destino"]):
        return {"evento": relato["evento"], "destino": relato["destino"], "desloca": None, "claro": False}
    pedido = _PEDIDO.match(norm)
    if not pedido:
        return None
    resto, claro = pedido["resto"].rstrip(" ?!."), bool(pedido["claro"])
    # O último "para" seguido de dia ou hora separa o evento do novo horário.
    for m in reversed(list(_PARA.finditer(resto))):
        if _tem_quando(resto[m.start():]):
            return {"evento": resto[:m.start()], "destino": resto[m.start():], "desloca": None, "claro": claro}
    if not claro and not pedido["desloca"]:
        return None
    duracao = _DURACAO.search(resto)
    if duracao:
        n = _VALOR.get(duracao[1]) or float(duracao[1])
        unidade = {"m": "minutes", "h": "hours", "d": "days", "s": "weeks", "w": "weeks"}[duracao[2][0]]
        desloca = timedelta(**{unidade: n})
        if (pedido["claro"] or pedido["desloca"]).startswith(("antecip", "adiant")):
            desloca = -desloca
        return {"evento": resto[:duracao.start()], "destino": "", "desloca": desloca, "claro": claro}
    if not claro:
        return None
    return {"evento": resto, "destino": "", "desloca": None, "claro": True}


def achar(pedido: dict, eventos: list[dict], agora: datetime, mes_primeiro: bool = False) -> tuple[str, list]:
    """Como busca_evento.procurar, só com o pedaço do pedido que fala do evento."""
    return busca_evento.procurar(eventos, "", pedido["evento"], agora, mes_primeiro)


def _horas(destino: str) -> list[tuple[int, int]]:
    horas = []
    for m in _HORA.finditer(destino):
        if m["meio"]:
            horas.append((12, 0))
            continue
        h, minuto = int(m["h"] or m["h2"]), int(m["m"] or m["m2"] or 0)
        depois = destino[m.end():m.end() + 20]
        if re.match(r"\s*e meia\b", depois):
            minuto = 30
        manha = re.match(r"(?: e meia)?\s*(?:am\b|d[ae] (?:manha|madrugada))", depois)
        tarde = re.match(r"(?: e meia)?\s*(?:pm\b|d[ae] (?:tarde|noite))", depois)
        # "às 3h" costuma ser 15h; a confirmação mostra a hora entendida.
        if h < 12 and (tarde or (1 <= h <= 6 and not manha and not re.match(r"0\d", m[0]))):
            h += 12
        if h > 23 or minuto > 59:
            return []
        horas.append((h, minuto))
    return horas


def novo_horario(pedido: dict, evento: dict, agora: datetime, mes_primeiro: bool = False) -> tuple[dict | None, str | None]:
    """(evento no novo horário, None) ou (None, chave_i18n_do_motivo). Sem hora nova, fica a mesma; idem o dia."""
    inicio, fim, dia_inteiro = evento["inicio"], evento["fim"], evento["dia_inteiro"]
    duracao = fim - inicio
    destino = pedido["destino"]
    if repeticao.ler(destino, agora):  # "muda a academia para toda terça"
        return None, "remarcar_so_um_dia"
    if pedido["desloca"] is not None:
        if dia_inteiro and pedido["desloca"] % timedelta(days=1):
            return None, "remarcar_sem_quando"
        novo_inicio = inicio + pedido["desloca"]
    else:
        dias = busca_evento.dias_no_texto(destino, agora.date(), mes_primeiro, para_marcar=True)
        horas = _horas(destino)
        if not dias:
            if _SEMANA_SEM_DIA.search(destino):
                dias = {inicio.date() + timedelta(days=7)}
            elif _DIA_SEGUINTE.search(destino):
                dias = {inicio.date() + timedelta(days=1)}
        if not dias and not horas or len(dias or ()) > 1 or len(horas) > 2:
            return None, "remarcar_sem_quando"
        dia = next(iter(dias)) if dias else inicio.date()
        novo_inicio = inicio.replace(year=dia.year, month=dia.month, day=dia.day)
        if horas:
            novo_inicio = novo_inicio.replace(hour=horas[0][0], minute=horas[0][1])
            if dia_inteiro:
                dia_inteiro, duracao = False, ferramentas.DURACAO_PADRAO
            if len(horas) == 2:  # "das 14h às 16h"
                fim_dito = novo_inicio.replace(hour=horas[1][0], minute=horas[1][1])
                if fim_dito <= novo_inicio:
                    return None, "evento_fim_antes_do_inicio"
                duracao = fim_dito - novo_inicio
    novo = {**evento, "inicio": novo_inicio, "fim": novo_inicio + duracao, "dia_inteiro": dia_inteiro}
    if (novo["inicio"], novo["fim"]) == (inicio, fim):
        return None, "remarcar_igual"
    if novo_inicio.date() < agora.date() or (not dia_inteiro and novo_inicio < agora):
        return None, "evento_no_passado"
    if novo_inicio > agora + timedelta(days=ferramentas.MAX_DIAS_A_FRENTE):
        return None, "evento_longe_demais"
    return novo, None


def conflitos(novo: dict, eventos: list[dict]) -> list[dict]:
    """Outros compromissos com hora marcada no mesmo horário."""
    if novo.get("dia_inteiro"):
        return []
    return [e for e in eventos if e["id"] != novo.get("id") and not e["dia_inteiro"]
            and e["inicio"] < novo["fim"] and e["fim"] > novo["inicio"]]
