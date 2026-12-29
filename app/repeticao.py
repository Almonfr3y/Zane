"""
Lê a repetição de um pedido de evento ("academia toda segunda e quarta às 7h").

É tudo por código: o modelo local não recebe nem devolve regra de repetição.
O resultado é uma RRULE (RFC 5545), o formato do Google Agenda.
"""
import os
import re
from datetime import date, datetime, time, timedelta, timezone

from app import busca_evento

_SIGLAS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
_DIA = (r"(?:segundas?|tercas?|quartas?|quintas?|sextas?)(?:[- ]feiras?)?|sabados?|domingos?|"
        r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?")
_PLURAL = (r"(?:segundas|tercas|quartas|quintas|sextas)(?:[- ]feiras?)?|sabados|domingos|"
           r"(?:mon|tues|wednes|thurs|fri|satur|sun)days")
_LISTA = rf"(?:{_DIA})(?:(?:\s*,\s*|\s+e\s+|\s+and\s+)(?:(?:as?|os?|toda|todo)\s+)?(?:{_DIA}))*"
_N = r"(\d{1,3}|duas|dois|tres|quatro|two|three|four)"
_VALOR = {"duas": 2, "dois": 2, "two": 2, "tres": 3, "three": 3, "quatro": 4, "four": 4}

_UTEIS = re.compile(r"\b(?:de )?segunda(?:[- ]feira)? a sexta(?:[- ]feira)?\b|\btodos? (?:os )?dias? (?:utei?s|util|de semana)\b"
                    r"|\b(?:nos )?dias uteis\b|\bevery weekday\b|\bmonday to friday\b")
_MENSAL = re.compile(r"\btodo (?:o )?dia (\d{1,2})\b(?: do mes)?|\bdia (\d{1,2}) de (?:todo|cada) (?:o )?mes\b"
                     r"|\btodo mes,? (?:no )?dia (\d{1,2})\b")
_SEMANAL = re.compile(rf"\b(?:tod[ao]s? (?:[ao]s? )?|every )({_LISTA})(?!\w)|\b(?:[ao]s |n[ao]s |on )?((?:{_PLURAL})"
                      rf"(?:(?:\s*,\s*|\s+e\s+|\s+and\s+)(?:[ao]s )?(?:{_PLURAL}))*)(?!\w)")
_DIARIO = re.compile(r"\btodo (?:santo )?dia\b|\btodos os dias\b|\bdiariamente\b|\bevery ?day\b|\bdaily at\b")
_INTERVALO = re.compile(rf"\ba cada {_N} (dias?|semanas?|mes(?:es)?)\b|\bevery {_N} (days|weeks|months)\b"
                        r"|\b(quinzenal(?:mente)?|semana sim,? semana nao|every other week)\b")
_GENERICO = re.compile(r"\b(?:tod[ao] (semana|mes|ano)|(semanal|mensal|anual)mente|every (week|month|year))\b")
_VEZES = re.compile(rf"(?:\b(?:por|durante|for) )?\b{_N} (?:vezes|times|sessoes|aulas)\b")
_POR = re.compile(rf"\b(?:por|durante|for) {_N} (semanas|weeks|meses|months|dias|days)\b")
_ATE = re.compile(r"\b(?:ate|until) (?:o |a )?(?=dia|\d{1,2}/\d|\d{1,2} de|" + _DIA + r"|january|march|june)([^,;.]+)")
_FREQ = {"d": "DAILY", "s": "WEEKLY", "w": "WEEKLY", "m": "MONTHLY", "a": "YEARLY", "y": "YEARLY"}


def _numero(texto: str) -> int:
    return _VALOR.get(texto) or int(texto)


def _dias(lista: str) -> set[int]:
    return {busca_evento._DIAS[p] for p in busca_evento._DIAS if re.search(rf"\b{p}", lista)}


def ler(texto: str, agora: datetime) -> dict | None:
    """{regra, dias, dia_do_mes, resto} ou None se o pedido não é de algo que se repete.

    `resto` é o pedido sem a repetição (para achar o nome e o primeiro dia); `dias`, os
    dias da semana (0 = segunda)."""
    t = busca_evento.normal(texto)
    if len(t) != len(texto):  # acento separado da letra: os recortes não bateriam
        texto = t
    recortes: list[tuple[int, int]] = []

    def tirar(padrao: re.Pattern) -> re.Match | None:
        nonlocal t
        m = padrao.search(t)
        if m:
            recortes.append(m.span())
            t = t[:m.start()] + ";" * (m.end() - m.start()) + t[m.end():]
        return m

    dias: set[int] = set()
    dia_do_mes, intervalo, freq = None, 1, None
    if tirar(_UTEIS):
        freq, dias = "WEEKLY", {0, 1, 2, 3, 4}
    elif m := tirar(_MENSAL):
        dia_do_mes = int(next(g for g in m.groups() if g))
        if not 1 <= dia_do_mes <= 31:
            return None
        freq = "MONTHLY"
    elif m := tirar(_SEMANAL):
        freq, dias = "WEEKLY", _dias(m[1] or m[2])
    elif tirar(_DIARIO):
        freq = "DAILY"
    if m := tirar(_INTERVALO):
        n, unidade = (m[1] or m[3], m[2] or m[4]) if not m[5] else ("2", "semana")
        intervalo, freq = _numero(n), _FREQ[unidade[0]]
        if freq == "DAILY" and intervalo % 7 == 1 and intervalo > 1:  # "a cada 15 dias" é semana sim, semana não
            intervalo -= 1
        if freq == "DAILY" and intervalo % 7 == 0:
            freq, intervalo = "WEEKLY", intervalo // 7
    elif freq is None and (m := tirar(_GENERICO)):
        freq = _FREQ[next(g for g in m.groups() if g)[0]]
    if freq is None or not 1 <= intervalo <= 99:
        return None

    vezes, ate = None, None
    if m := tirar(_VEZES):
        vezes = _numero(m[1])
    elif m := tirar(_POR):
        n, unidade = _numero(m[1]), m[2][0]
        por_semana = max(1, len(dias)) if freq == "WEEKLY" else 7
        if unidade in "sw" and freq in ("WEEKLY", "DAILY"):
            vezes = max(1, n * por_semana // intervalo)
        elif unidade == "d" and freq == "DAILY":
            vezes = max(1, n // intervalo)
        elif unidade == "m" and freq == "MONTHLY":
            vezes = max(1, n // intervalo)
        elif unidade == "m":
            ate = agora.date() + timedelta(days=30 * n)
    elif m := tirar(_ATE):
        limites = busca_evento.dias_no_texto(m[1], agora.date(), para_marcar=True)
        ate = max(limites) if limites else None

    resto = texto
    for inicio, fim in recortes:
        resto = resto[:inicio] + " " * (fim - inicio) + resto[fim:]
    if freq == "WEEKLY" and not dias:  # "sexta às 15h, a cada 15 dias"
        citados = busca_evento.dias_no_texto(resto, agora.date(), para_marcar=True)
        dias = {d.weekday() for d in citados or ()}
    partes = [f"FREQ={freq}"]
    if intervalo > 1:
        partes.append(f"INTERVAL={intervalo}")
    if dias:
        partes.append("BYDAY=" + ",".join(_SIGLAS[d] for d in sorted(dias)))
    if dia_do_mes:
        partes.append(f"BYMONTHDAY={dia_do_mes}")
    if vezes:
        partes.append(f"COUNT={vezes}")
    elif ate:
        fim_do_dia = datetime.combine(ate, time(23, 59, 59), agora.tzinfo).astimezone(timezone.utc)
        partes.append(f"UNTIL={fim_do_dia:%Y%m%dT%H%M%SZ}")
    return {"regra": "RRULE:" + ";".join(partes), "dias": dias, "dia_do_mes": dia_do_mes, "resto": resto}


def primeiro_dia(rep: dict, hora: time, agora: datetime, mes_primeiro: bool = False) -> date | None:
    """O primeiro dia da série: o que o pedido diz ("a partir de 10/01") ou o próximo que serve."""
    ditos = busca_evento.dias_no_texto(rep["resto"], agora.date(), mes_primeiro, para_marcar=True)
    dia = min(ditos) if ditos else agora.date()
    if not ditos and hora <= agora.time():
        dia += timedelta(days=1)
    for _ in range(370):
        if (not rep["dias"] or dia.weekday() in rep["dias"]) and rep["dia_do_mes"] in (None, dia.day):
            return dia
        dia += timedelta(days=1)
    return None


_NOMES = {
    "pt-BR": ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}


def descrever(regra: str, locale: str, fuso=None) -> str:
    """"toda segunda e quarta, até 30/06/2027"."""
    en = locale == "en"
    p = dict(x.split("=", 1) for x in regra.removeprefix("RRULE:").split(";"))
    n = int(p.get("INTERVAL", 1))
    unidade = {"DAILY": ("dias", "days"), "WEEKLY": ("semanas", "weeks"), "MONTHLY": ("meses", "months"),
               "YEARLY": ("anos", "years")}[p["FREQ"]][en]
    dias = [_SIGLAS.index(s) for s in p.get("BYDAY", "").split(",") if s]
    nomes = [_NOMES["en" if en else "pt-BR"][d] for d in dias]
    lista = (" and " if en else " e ").join([x for x in (", ".join(nomes[:-1]), nomes[-1]) if x]) if nomes else ""
    if n > 1:
        texto = ", ".join(x for x in (lista, f"every {n} {unidade}" if en else f"a cada {n} {unidade}") if x)
    elif dias == [0, 1, 2, 3, 4]:
        texto = "every weekday" if en else "de segunda a sexta"
    elif lista:
        texto = f"every {lista}" if en else ("todo " if dias[0] >= 5 else "toda ") + lista
    elif p.get("BYMONTHDAY"):
        texto = f"every month on day {p['BYMONTHDAY']}" if en else f"todo dia {p['BYMONTHDAY']}"
    else:
        texto = {"DAILY": ("todo dia", "every day"), "WEEKLY": ("toda semana", "every week"),
                 "MONTHLY": ("todo mês", "every month"), "YEARLY": ("todo ano", "every year")}[p["FREQ"]][en]
    if p.get("COUNT"):
        texto += f", {p['COUNT']} times" if en else f", {p['COUNT']} vezes"
    elif p.get("UNTIL"):
        ate = datetime.strptime(p["UNTIL"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(fuso)
        texto += f", until {ate:%m/%d/%Y}" if en else f", até {ate:%d/%m/%Y}"
    return texto


def fuso_local(agora: datetime) -> str:
    """Nome IANA do fuso do computador (o Google exige nos eventos que se repetem)."""
    nome = os.environ.get("TZ", "").lstrip(":") or os.path.realpath("/etc/localtime").partition("zoneinfo/")[2]
    if "/" in nome:
        return nome
    # Windows, ou fuso sem nome: um fuso fixo com a mesma diferença (o sinal de Etc/GMT é invertido).
    horas = round((agora.utcoffset() or timedelta(0)).total_seconds() / 3600)
    return f"Etc/GMT{-horas:+d}" if horas else "UTC"
