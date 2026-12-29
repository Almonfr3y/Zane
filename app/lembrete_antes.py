"""
"Me avisa 30 minutos antes do dentista", "me lembra de levar os exames 1 hora antes da consulta".

O horário vem do compromisso na agenda, lido na hora do pedido. Tudo por código.
"""
import re
from datetime import datetime, time, timedelta

from app import busca_evento, google_agenda
from app import lembrete_texto as lt

PADRAO = timedelta(minutes=30)  # "me avisa antes do dentista"
_ANTES = re.compile(
    rf"(?:\b(?:uns |umas |com |faltando )?(?:(?P<meia>meia hora|half an hour)|(?P<qtd>{lt._N}) ?(?P<un>minut(?:inh)?os?|min|hor(?:inh)?as?|hrs?|h|dias?|semanas?|"
    r"minutes?|hours?|days?|weeks?)(?P<e_meia> e meia)?) (?:de antecedencia |antes |before )(?:d[aeo]s? |para [ao]s? |(?=the |my ))"
    rf"|\b(?:quando )?falt(?:ar|arem|ando) (?:(?P<meia2>meia hora)|(?P<qtd2>{lt._N}) ?(?P<un2>minutos?|min|horas?|h|dias?)) (?:para?|pr)(?: ?[ao]s?)? "
    r"|\b(?:n?a )?(?P<vespera>vespera) d[aeo]s? |\b(?:antes d[aeo]s? |before (?=the |my )))"
    r"(?:(?:meus?|minhas?|the|my) )*(?P<evento>\S.*)$")
_DEPOIS_O_QUE = re.compile(r",? (?:de|para|pra|to|que)(?: eu)? (?=(?:me |se )?[a-z]{2,}(?:ar|er|ir)(?:-\w+)?\b)")


def _antecedencia(m: re.Match) -> timedelta | None:
    if m["vespera"]:
        return timedelta(days=1)
    if m["meia"] or m["meia2"]:
        return timedelta(minutes=30)
    qtd = m["qtd"] or m["qtd2"]
    if not qtd:
        return None
    un = (m["un"] or m["un2"])[0]
    if un == "m":
        return timedelta(minutes=lt._numero(qtd))
    if un == "h":
        return timedelta(hours=lt._numero(qtd), minutes=30 if m["e_meia"] else 0)
    return timedelta(days=lt._numero(qtd) * (7 if un in "sw" else 1))


def ler(resto: str) -> dict | None:
    """{"texto", "evento", "falta"}; `falta` None = não disse quanto antes. None = não é um pedido desses."""
    forma = lt.mesma_forma(resto)
    m = _ANTES.search(forma)
    if not m:
        return None
    if re.match(r"(?:de |d?o |d?a )?(?:que|qual|quais|quem|quando|onde|como|what|who|which)\b(?! faltar)", forma):
        return None  # "me lembra o que tem antes do dentista"
    texto, evento = resto[:m.start()].strip(" ,"), resto[m.start("evento"):].strip(" ,.!?")
    if not texto and (corte := _DEPOIS_O_QUE.search(lt.mesma_forma(evento))):
        texto, evento = evento[corte.end():], evento[:corte.start()]
    return {"texto": texto, "evento": evento, "falta": _antecedencia(m)}


def _o_proximo(achados: list[dict]) -> list[dict]:
    """As repetições de um mesmo compromisso contam como um: vale a primeira."""
    return achados[:1] if len({e["titulo"].strip().lower() for e in achados}) == 1 else achados


def achar(pedido: dict, agora: datetime, mes_primeiro: bool) -> tuple[str, list]:
    """Como busca_evento.procurar. Sem "quanto antes", exige o nome inteiro: "antes do almoço" não é a agenda."""
    if pedido["falta"] is None:
        try:
            if not google_agenda.conectado():
                return "nenhum", []
            eventos = google_agenda.listar_eventos(agora)
        except google_agenda.ErroAgenda:
            return "nenhum", []
        nomes = busca_evento.palavras(pedido["evento"])
        eventos = [e for e in eventos if nomes and nomes <= busca_evento.palavras(e["titulo"])]
    else:
        eventos = google_agenda.listar_eventos(agora)
    futuros = [e for e in eventos if e["inicio"] > agora]
    situacao, achados = busca_evento.procurar(futuros, "", pedido["evento"], agora, mes_primeiro)
    if situacao == "varios" and busca_evento.dias_no_texto(pedido["evento"], agora.date(), mes_primeiro) is None:
        achados = _o_proximo(achados)
        situacao = "um" if len(achados) == 1 else "varios"
    return situacao, achados


def momento(evento: dict, falta: timedelta | None, agora: datetime) -> datetime:
    inicio = evento["inicio"]
    falta = PADRAO if falta is None else falta
    if evento["dia_inteiro"] or falta.days and falta.seconds == 0 and inicio.time() < time(7):
        # Sem hora para contar de trás para a frente: às 9h do dia que a pessoa pediu.
        return lt.no_fuso(datetime.combine(inicio.date() - timedelta(days=falta.days), lt.HORA_SEM_HORARIO), agora)
    return inicio - falta
