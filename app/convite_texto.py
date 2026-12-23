"""
Acha, por código, o dia e a hora de uma reunião escrita no texto de um e-mail.

Puro. O evento vai para a agenda sem a pessoa conferir, então só vale o que
está claro: um dia e um horário. Com duas opções, outro fuso ou uma hora que
pode ser da manhã ou da tarde, devolve o motivo em vez de escolher.
"""
import re
from datetime import datetime, timedelta

from app import busca_evento, ferramentas

SEM_DIA, SEM_HORA = "convite_sem_dia", "convite_sem_hora"
VARIOS_DIAS, VARIAS_HORAS = "convite_varios_dias", "convite_varias_horas"
OUTRO_FUSO, HORA_DUVIDOSA = "convite_outro_fuso", "convite_hora_duvidosa"

_CITACAO = re.compile(
    r"^\s*(?:>|-{2,}\s*(?:mensagem original|original message|mensagem encaminhada|forwarded message)|_{10,}\s*$|-- ?$|"
    r"(?:em|on)\b.{0,200}(?:escreveu|wrote):?\s*$|(?:de|from): .+)", re.IGNORECASE)

_CONVITE = re.compile(
    r"\b(?:reuni(?:ao|oes|rmos|r)|reunimos|encontro|encontrar(?:mos)?|conversa(?:r|rmos)?|call|chamada|ligacao|videochamada|entrevista|"
    r"consulta|almoco|jantar|cafe|apresentacao|alinhamento|bate-?papo|daily|visita|convite|convido|convidar|convidamos|"
    r"meeting|meet|interview|lunch|dinner|coffee|chat|catch up|invite|invited|appointment)\b")
_MUDANCA = re.compile(
    r"\b(?:cancelad[ao]s?|cancelar(?:am)?|cancelamos|cancelei|desmarca\w*|adiad[ao]s?|adiar|adiamos|remarca\w*|reagenda\w*|"
    r"nao (?:vai|havera|teremos|vamos) (?:mais )?(?:ter |fazer |acontecer )?(?:a )?(?:reuniao)?|"
    r"cancell?ed|postponed|rescheduled?)\b")

_H = r"(?:\d{1,2}(?::\d{2}(?!\d)|\s*h(?:oras?|rs?)?(?:\s?[0-5]\d)?(?![a-z0-9]))|\d{1,2}(?=\s*(?:am|pm)\b)|meio[- ]dia|noon)"
_PERIODO = r"(?:\s*(?:am|pm)\b|\s*(?:horas?\s*)?(?:da|in the|de)\s+(?:manha|tarde|noite|morning|afternoon|evening)\b)?"
_HORA_SOLTA = r"\d{1,2}(?![\d/:.,-]|\s*(?:pessoas|dias|de\s|min|%))"
_INTERVALO = re.compile(rf"\b(?:(?:das?|de|from)\s+)?({_H}|(?<=das )\d{{1,2}}|(?<=from )\d{{1,2}})({_PERIODO})\s*"
                        rf"(?:as|ate as|ate|a|to|until|-|–)\s*({_H}|{_HORA_SOLTA})({_PERIODO})")
_HORARIO = re.compile(rf"\b(?:(?:as|at)\s+({_H}|{_HORA_SOLTA})|({_H}))({_PERIODO})")
# Tempo que não é horário: duração ("reunião de 2h"), prazo ("em até 48h", "até as 18h") e antecedência.
_NAO_E_HORARIO = re.compile(
    r"\b(?:(?:de|por|durante|dura(?:cao)?(?: de)?|cerca de|aproximadamente|umas?|uns|em|for|in|within|about)\s+(?:ate\s+)?"
    r"\d{1,3}\s*(?:h|hs|hrs?|horas?|hours?)(?:\s?[0-5]\d)?(?![a-z0-9])(?!\s*(?:as|ate|a|-|–|to)\s*\d)(?!\s*da\s)|"
    r"(?:ate|until|by|before|antes)\s+(?:as\s+|das\s+|de\s+)?\d{1,2}(?::\d{2}|\s*(?:h|horas?|am|pm)(?:\d{2})?)?(?![a-z0-9/])|"
    r"\d{1,3}\s*(?:h|horas?|hours?)\s+(?:de\s+)?(?:duracao|antes|antecedencia|uteis|before|long))")
_ENTRE = re.compile(rf"\b(?:entre|between)\s+(?:as\s+)?(?:{_H}|\d{{1,2}})\s*(?:e|and)\s*(?:as\s+)?(?:{_H}|\d{{1,2}})")
_OUTRO_FUSO = re.compile(
    r"\b(?:gmt|utc|est|edt|pst|pdt|cst|cet|cest|bst)\b|\b(?:horario|hora) (?:local )?(?:de|do|da) (?!brasilia|brasil|inicio|termino|reuniao|almoco|trabalho)[a-z]|"
    r"\b(?:eastern|pacific|central|london|new york) time\b")
_SEMANA_QUE_VEM = re.compile(r"\b(?:semana que vem|proxima semana|next week)\b")


def sem_citacao(corpo: str) -> str:
    """Só o texto novo: corta as respostas anteriores e a assinatura."""
    linhas = []
    for linha in (corpo or "").splitlines():
        if _CITACAO.match(linha):
            break
        linhas.append(linha)
    return "\n".join(linhas).strip()


def parece_convite(texto: str) -> bool:
    """Peneira barata antes de perguntar ao modelo. Cancelamento e mudança de reunião não passam."""
    normal = busca_evento.normal(texto)
    return bool(_CONVITE.search(normal)) and not _MUDANCA.search(normal)


def _dia(texto: str, enviado: datetime, mes_primeiro: bool):
    """(dia, None) ou (None, motivo). Conta a partir do dia em que o e-mail foi enviado."""
    normal = busca_evento.normal(texto)
    hoje = enviado.date()
    da_semana = {busca_evento._DIAS[m.group(1)] for m in busca_evento._RE_DIA_SEMANA.finditer(normal)}
    sem_semana = busca_evento._RE_DIA_SEMANA.sub(" ", normal)
    escritos = busca_evento.dias_no_texto(sem_semana, hoje, mes_primeiro, para_marcar=True)
    if escritos is None and re.search(r"\b\d{1,2}/\d{1,2}\b", normal):
        return None, SEM_DIA  # uma data que não existe
    if escritos:
        if len(escritos) > 1:
            return None, VARIOS_DIAS
        (dia,) = escritos
        # "quinta, 07/01" é um dia só; se não batem, alguém errou e não dá para saber qual vale.
        return (dia, None) if da_semana <= {dia.weekday()} else (None, VARIOS_DIAS)
    if not da_semana:
        return None, SEM_DIA
    # "quinta que vem" pode ser esta ou a outra; "quinta da semana que vem" é uma só.
    if len(da_semana) > 1 or (not _SEMANA_QUE_VEM.search(normal)
                              and re.search(r"\bque vem\b|\bproxim[ao]\b|\bnext\b", normal)):
        return None, VARIOS_DIAS
    dias = busca_evento.dias_no_texto(normal, hoje, mes_primeiro, para_marcar=True)
    return (next(iter(dias)), None) if dias and len(dias) == 1 else (None, VARIOS_DIAS)


def _hora(escrita: str, periodo: str) -> tuple[int, int] | None:
    """(hora, minuto) em 24 h, ou None se não dá para saber se é da manhã ou da tarde."""
    if re.match(r"meio|noon", escrita):
        return 12, 0
    numeros = [int(n) for n in re.findall(r"\d+", escrita)]
    h, m = numeros[0], numeros[1] if len(numeros) > 1 else 0
    if h > 23 or m > 59:
        return None
    if re.search(r"pm|tarde|noite|afternoon|evening", periodo):
        return (h + 12 if h < 12 else h), m
    if re.search(r"am\b|manha|morning", periodo):
        return (0 if h == 12 else h), m
    if re.match(r"0\d", escrita):  # "03:00" é relógio de 24 h
        return h, m
    if h in (0, 6):
        return None
    return (h + 12 if h < 6 else h), m  # reunião "às 3h" é às 15h


def quando(texto: str, enviado: datetime, mes_primeiro: bool = False) -> tuple[datetime | None, datetime | None, str | None]:
    """(início, fim, None), ou (None, None, chave_i18n_do_motivo) se o dia ou a hora não está claro."""
    normal = busca_evento.normal(texto)
    dia, motivo = _dia(texto, enviado, mes_primeiro)
    if motivo:
        return None, None, motivo
    if _OUTRO_FUSO.search(normal):
        return None, None, OUTRO_FUSO
    if _ENTRE.search(normal):
        return None, None, VARIAS_HORAS
    intervalos, horas = set(), set()

    def anotar_intervalo(m: re.Match) -> str:
        fim = _hora(m.group(3), m.group(4))
        inicio = _hora(m.group(1), m.group(2) or (m.group(4) if re.search(r"[ap]m|manha|morning", m.group(4) or "") else ""))
        intervalos.add((inicio, fim))
        return " ; "

    resto = _INTERVALO.sub(anotar_intervalo, normal)
    resto = _NAO_E_HORARIO.sub(" ; ", resto)
    for m in _HORARIO.finditer(resto):
        horas.add(_hora(m.group(1) or m.group(2), m.group(3) or ""))
    if len(intervalos) == 1:
        ((inicio, fim),) = intervalos
        if horas - {inicio, fim}:
            return None, None, VARIAS_HORAS
    elif intervalos or len(horas) > 1:
        return None, None, VARIAS_HORAS
    elif horas:
        inicio, fim = horas.pop(), None
    else:
        return None, None, SEM_HORA
    if inicio is None or (intervalos and (fim is None or fim <= inicio)):
        return None, None, HORA_DUVIDOSA
    comeco = datetime(dia.year, dia.month, dia.day, *inicio, tzinfo=enviado.tzinfo)
    termino = comeco.replace(hour=fim[0], minute=fim[1]) if fim else comeco + ferramentas.DURACAO_PADRAO
    return comeco, termino, None


def titulo(do_modelo, assunto: str, texto: str) -> str:
    """O título do modelo, se só usa palavras do e-mail; senão, o assunto."""
    nome = " ".join(do_modelo.split()) if isinstance(do_modelo, str) else ""
    palavras = busca_evento.palavras(nome)
    if palavras and palavras <= busca_evento.palavras(f"{assunto} {texto}"):
        return (nome[0].upper() + nome[1:])[:ferramentas.MAX_TITULO]
    limpo = re.sub(r"^\s*(?:(?:re|res|fwd?|enc)\s*:\s*)+", "", " ".join((assunto or "").split()), flags=re.IGNORECASE)
    return limpo[:ferramentas.MAX_TITULO]


def tem_hora(texto: str) -> bool:
    return bool(_HORARIO.search(busca_evento.normal(texto)))
