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
_RE_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})\b")
_RE_DIA_DO_MES = re.compile(r"\bdia (\d{1,2})\b")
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
    "next and it that this".split()
)


def _normal(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in sem_acento if not unicodedata.combining(c))


def palavras(texto: str) -> set[str]:
    return {p for p in re.findall(r"[a-z0-9]+", _normal(texto))
            if p not in _VAZIAS and p not in _DIAS and not re.fullmatch(r"\d+h?\d*", p)}


def dias_no_texto(texto: str, hoje: date, mes_primeiro: bool = False) -> set[date] | None:
    """Dias citados no pedido, ou None se não citou nenhum.

    Um dia da semana ambíguo ("quinta" dito numa quinta, "sexta que vem") devolve as duas datas possíveis.
    """
    t = _normal(texto)
    dias = set()
    if re.search(r"\bdepois de amanha\b|\bday after tomorrow\b", t):
        dias.add(hoje + timedelta(days=2))
    elif re.search(r"\bamanha\b|\btomorrow\b", t):
        dias.add(hoje + timedelta(days=1))
    if re.search(r"\bhoje\b|\btoday\b", t):
        dias.add(hoje)
    for m in _RE_DIA_SEMANA.finditer(t):
        falta = (_DIAS[m.group(1)] - hoje.weekday()) % 7
        dias.add(hoje + timedelta(days=falta))
        if falta == 0 or re.search(r"\bque vem\b|\bproxim[ao]\b|\bnext\b", t):
            dias.add(hoje + timedelta(days=falta + 7))
    for m in _RE_DATA.finditer(t):
        d, mes = int(m.group(1)), int(m.group(2))
        if mes_primeiro:
            d, mes = mes, d
        dias |= _proxima_data(hoje, d, mes)
    for m in _RE_DIA_DO_MES.finditer(t):
        if not re.match(r"/\d", t[m.end():]):
            dias |= _proxima_data(hoje, int(m.group(1)))
    return dias or None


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
    horas = {(int(m.group(1)), int(m.group(2) or m.group(3) or 0)) for m in _RE_HORA.finditer(_normal(texto))}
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
        pontos = [(len(procuradas & palavras(e["titulo"])), e) for e in eventos]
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
