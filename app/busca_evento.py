"""
Acha, entre os eventos da agenda, aquele que a pessoa quer desmarcar.

É tudo por código: o modelo local erra datas ("sexta" vira quinta), e apagar o
evento errado é pior que perguntar. Sem um único candidato claro, quem chama
mostra as opções em vez de escolher.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

_DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6,
         "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_RE_DIA_SEMANA = re.compile(r"\b(" + "|".join(_DIAS) + r")\b")
_MESES = {nome: n for n, nomes in enumerate((
    "janeiro january", "fevereiro february", "marco march", "abril april", "maio may", "junho june", "julho july",
    "agosto august", "setembro september", "outubro october", "novembro november", "dezembro december"), 1)
    for nome in nomes.split()}
_NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "one": 1, "two": 2, "three": 3}
_M = "(" + "|".join(_MESES) + ")"
_ANO = r"(?:,? (?:de |of )?(\d{4}))?\b"
_RE_DATA = re.compile(r"\b(?:dia )?(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b")
_RE_DIA_MES = re.compile(r"\b(?:dia )?(\d{1,2})(?:o|st|nd|rd|th)? (?:de |of )?" + _M + _ANO)
_RE_MES_DIA = re.compile(r"\b" + _M + r" (\d{1,2})(?:st|nd|rd|th)?" + _ANO)
_RE_DAQUI_A = re.compile(r"\b(?:daqui a|daqui|in) (\d{1,2}|" + "|".join(_NUMEROS) + r") (dias?|semanas?|days?|weeks?)\b")
_RE_DIA_DO_MES = re.compile(r"\bdia (\d{1,2})\b(?:o)?( d[oe] (?:mes que vem|proximo mes))?")
_RE_HORA = re.compile(r"\b(\d{1,2})(?::(\d{2})|\s*h(?:oras?)?(\d{2})?\b)")

# Palavras do pedido que não fazem parte do nome do evento.
_VAZIAS = set(
    "a o as os um uma uns umas de do da dos das no na nos nas em para pra pro por com que e eu me meu minha meus "
    "minhas ele ela esse essa este esta isso aquele aquela zane favor pode poderia quero queria preciso marquei "
    "marcado marcada marcou criei criado agendei agendado agendada tinha tenho foi "
    "desmarca desmarque desmarcar cancela cancele cancelar apaga apague apagar remove remova remover exclui exclua "
    "excluir deleta delete deletar tira tire tirar evento eventos compromisso compromissos agenda agendamento "
    "calendario google horas hora h dia hoje amanha depois proxima proximo vem semana feira as ao "
    "the my an of on at in to for i please can you cancel remove event appointment calendar from today tomorrow "
    "next and it that this tudo".split()
)


def normal(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in sem_acento if not unicodedata.combining(c))


def palavras(texto: str) -> set[str]:
    return {p for p in re.findall(r"[a-z0-9]+", normal(texto))
            if p not in _VAZIAS and p not in _DIAS and not re.fullmatch(r"\d+h?\d*", p)}


def _no_singular(nomes: set[str]) -> set[str]:
    """"desmarca as academias" e "cancela as reuniões" acham "Academia" e "Reunião"."""
    return {p[:-3] + "ao" if p.endswith("oes") else p[:-1] if len(p) > 3 and p.endswith("s") else p for p in nomes}


def dias_no_texto(texto: str, hoje: date, mes_primeiro: bool = False, para_marcar: bool = False) -> set[date] | None:
    """Dias citados no pedido, ou None se não citou nenhum.

    Um dia da semana ambíguo ("quinta" dito numa quinta, "sexta que vem") devolve as duas datas
    possíveis. Com `para_marcar`, devolve só a próxima, sem contar hoje (para hoje se diz "hoje").
    """
    t = normal(texto)
    dias = set()

    def tirar(padrao: re.Pattern) -> list[re.Match]:
        """Acha e apaga do texto, para "20 de janeiro" não ser lido de novo como "dia 20"."""
        nonlocal t
        achados = list(padrao.finditer(t))
        t = padrao.sub(" ; ", t)
        return achados

    for m in tirar(_RE_DATA):
        d, mes = int(m.group(1)), int(m.group(2))
        if mes_primeiro:
            d, mes = mes, d
        dias |= _data(hoje, d, mes, m.group(3))
    for m in tirar(_RE_DIA_MES):
        dias |= _data(hoje, int(m.group(1)), _MESES[m.group(2)], m.group(3))
    for m in tirar(_RE_MES_DIA):
        dias |= _data(hoje, int(m.group(2)), _MESES[m.group(1)], m.group(3))
    for m in tirar(_RE_DAQUI_A):
        n = _NUMEROS.get(m.group(1)) or int(m.group(1))
        dias.add(hoje + timedelta(days=n * (7 if m.group(2)[0] in "sw" else 1)))
    for m in tirar(_RE_DIA_DO_MES):
        if m.group(2):  # "dia 5 do mês que vem"
            ano, mes = (hoje.year + 1, 1) if hoje.month == 12 else (hoje.year, hoje.month + 1)
            dias |= _data(hoje, int(m.group(1)), mes, str(ano))
        else:
            dias |= _proxima_data(hoje, int(m.group(1)))

    if re.search(r"\bdepois de amanha\b|\bday after tomorrow\b", t):
        dias.add(hoje + timedelta(days=2))
    elif re.search(r"\bamanha\b|\btomorrow\b", t):
        dias.add(hoje + timedelta(days=1))
    if re.search(r"\bhoje\b|\btoday\b", t):
        dias.add(hoje)
    semana_que_vem = re.search(r"\bsemana que vem\b|\bproxima semana\b|\bnext week\b", t)
    for m in _RE_DIA_SEMANA.finditer(t):
        if semana_que_vem:
            dias.add(hoje + timedelta(days=7 - hoje.weekday() + _DIAS[m.group(1)]))
            continue
        falta = (_DIAS[m.group(1)] - hoje.weekday()) % 7
        if para_marcar:
            dias.add(hoje + timedelta(days=falta or 7))
            continue
        dias.add(hoje + timedelta(days=falta))
        if falta == 0 or re.search(r"\bque vem\b|\bproxim[ao]\b|\bnext\b", t):
            dias.add(hoje + timedelta(days=falta + 7))
    return dias or None


def _data(hoje: date, dia: int, mes: int, ano: str | None) -> set[date]:
    if not ano:
        return _proxima_data(hoje, dia, mes)
    try:
        return {date(int(ano) + (2000 if len(ano) == 2 else 0), mes, dia)}
    except ValueError:
        return set()


def _proxima_data(hoje: date, dia: int, mes: int | None = None) -> set[date]:
    """A próxima ocorrência do dia (e mês). Conjunto vazio se a data não existe."""
    ano, m = hoje.year, mes or hoje.month
    for _ in range(13):
        try:
            d = date(ano, m, dia)
            if d >= hoje:
                return {d}
        except ValueError:
            if mes and not (mes == 2 and dia == 29):
                return set()
        if mes:
            ano += 1
        else:
            ano, m = (ano + 1, 1) if m == 12 else (ano, m + 1)
    return set()


def _na_hora(evento: dict, texto: str) -> bool:
    horas = {(int(m.group(1)), int(m.group(2) or m.group(3) or 0)) for m in _RE_HORA.finditer(normal(texto))}
    if not horas:
        return True
    if evento["dia_inteiro"]:
        return False
    inicio = evento["inicio"]
    # "às 3h" costuma ser 15h.
    return any(inicio.minute == mi and inicio.hour in (h, h + 12) for h, mi in horas)


def procurar(eventos: list[dict], titulo: str, texto: str, agora: datetime, mes_primeiro: bool = False) -> tuple[str, list]:
    """Devolve ("um", [evento]), ("varios", [...]), ("nenhum", []) ou ("sem_criterio", []).

    `titulo` é o que o modelo entendeu; se não bater com nada, valem as palavras do próprio pedido.
    """
    dias = dias_no_texto(texto, agora.date(), mes_primeiro)
    com_nome = []
    houve_nome = False
    for procuradas in (palavras(titulo), palavras(texto)):
        if not procuradas:
            continue
        houve_nome = True
        pontos = [(len(_no_singular(procuradas) & _no_singular(palavras(e["titulo"]))), e) for e in eventos]
        melhor = max((p for p, _ in pontos), default=0)
        if melhor:
            com_nome = [e for p, e in pontos if p == melhor]
            break
    if not houve_nome:
        if dias is None:
            return "sem_criterio", []
        com_nome = eventos
    if not com_nome:
        return "nenhum", []

    achados = [e for e in com_nome if (dias is None or e["inicio"].date() in dias) and _na_hora(e, texto)]
    if len(achados) == 1:
        return "um", achados
    if achados:
        return "varios", achados
    # O nome existe, mas em outro dia ou hora: mostra, nunca escolhe sozinho.
    return ("varios", com_nome) if houve_nome else ("nenhum", [])
