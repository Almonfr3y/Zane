"""
Mostra os compromissos da agenda: os de hoje no cartão "Resumo da manhã" e os
de qualquer período no chat ("o que tenho amanhã?", "quando é o dentista?").

Os eventos são lidos na hora e formatados por código. Nada passa pelo modelo
(que inventaria horários) nem fica guardado com o resumo.
"""
import re
from datetime import date, datetime, time, timedelta

from app import remarcar_evento, busca_evento, ferramentas, google_agenda
from app.i18n import locale_atual, t

MAX_LINHAS = 30
DIAS_PADRAO = 7

_PERGUNTA = set("o que quais qual quando quantos onde tenho tem terei ha vou fazer faco marcado marcada coisa coisas "
                "algo alguma algum mostra mostre ver veja lista liste como esta ta livre ocupado semana mes fim final "
                "inicio sao era eh sera ser to estou estar eu alguem pra fazer meus minhas ontem manha tarde noite what when do have is are there show list my week weekend "
                "month yesterday morning afternoon evening "
                "cheia cheio corrida corrido tranquila tranquilo lotada lotado mesmo ai compromissos "
                "vai horario data dias proximos proximas days time date scheduled".split())
_COMECO = r"^(?:(?:oi|ola|ei|bom dia|boa tarde|boa noite|e ai) )?(?:zane )?(?:me )?(?:e )?"
_COMO_ESTA = (r"(?:(?:como|que tal) (?:que )?(?:ta|esta|vai ser|vai estar|sera|e|fica|anda) (?:o |a )?(?:meu dia|minha)\b"
              r"|(?:o )?meu dia (?:ta|esta|vai ser)\b"
              r"|(?:a )?minha (?:agenda|semana|manha|tarde|noite|segunda|terca|quarta|quinta|sexta)(?: feira)?(?: que vem)? (?:ta|esta|vai estar|vai ser)\b)")


def eventos_do_dia(eventos: list[dict], dia: date) -> list[dict]:
    """Eventos que acontecem em `dia`, inclusive os que começaram antes e ainda não acabaram."""
    def acontece(e: dict) -> bool:
        comeco = datetime.combine(dia, time.min, e["inicio"].tzinfo)
        return e["inicio"].date() == dia or (e["inicio"] < comeco < e["fim"])
    return [e for e in eventos if acontece(e)]


def hoje(agora: datetime) -> list[dict]:
    """Compromissos de hoje, do começo ao fim do dia. Levanta google_agenda.ErroAgenda."""
    meia_noite = datetime.combine(agora.date(), time.min, agora.tzinfo)
    return eventos_do_dia(google_agenda.listar_eventos(meia_noite, dias=1), agora.date())


def periodo(texto: str, hoje_: date, mes_primeiro: bool = False) -> list[date] | None:
    """Os dias de que o pedido fala, em ordem, ou None se não fala de nenhum."""
    normal = busca_evento.normal(texto)
    segunda = hoje_ - timedelta(days=hoje_.weekday())

    def intervalo(de: date, ate: date) -> list[date]:
        return [de + timedelta(days=n) for n in range((ate - de).days + 1)]

    if re.search(r"\b(fim|final) de semana\b|\bweekend\b", normal):
        depois = 7 if re.search(r"\bque vem\b|\bproxim[oa]\b|\bnext\b", normal) and hoje_.weekday() >= 5 else 0
        return [d for d in intervalo(segunda + timedelta(days=5 + depois), segunda + timedelta(days=6 + depois)) if d >= hoje_]
    dias = busca_evento.dias_no_texto(texto, hoje_, mes_primeiro)
    if dias:
        return sorted(dias)
    if re.search(r"\bontem\b|\byesterday\b", normal):
        return [hoje_ - timedelta(days=1)]
    proximos = re.search(r"\bproximos (\d{1,2}) dias\b|\bnext (\d{1,2}) days\b", normal)
    if proximos:
        return intervalo(hoje_, hoje_ + timedelta(days=max(1, int(proximos.group(1) or proximos.group(2))) - 1))
    if re.search(r"\bsemana que vem\b|\bproxima semana\b|\bnext week\b", normal):
        return intervalo(segunda + timedelta(days=7), segunda + timedelta(days=13))
    if re.search(r"\b([nd]?es[st]a|da|a|minha) semana\b|\bthis week\b", normal):
        return intervalo(hoje_, segunda + timedelta(days=6))
    if re.search(r"\b([nd]?es[st]e|do) mes\b(?! que vem)|\bthis month\b", normal):
        proximo = (hoje_.replace(day=1) + timedelta(days=32)).replace(day=1)
        return intervalo(hoje_, proximo - timedelta(days=1))
    return None


def _nomes(texto: str) -> set[str]:
    return busca_evento.palavras(texto) - _PERGUNTA


def _pergunta_geral(texto: str, normal: str, dias: list[date] | None) -> bool:
    """"O que tenho amanhã?", "tô livre sexta?", "mostra minha agenda": sem nenhum outro assunto."""
    if _nomes(texto):
        return False
    if re.search(_COMECO + r"(?:o que|oque|que|quais|qual|mostr[ae]|ver|veja|list[ae]|como (?:esta|ta)|tenho|tem|what|show|do i)\b.*"
                 r"\b(?:agenda|calendario|meus (?:compromissos|eventos)|compromissos?|my (?:calendar|events|appointments))\b", normal):
        return True
    if re.search(_COMECO + r"(?:o que|oque|what)\b.*\b(?:tenho|do i have)\b.*\b(?:marcad[oa]|agendad[oa]|scheduled)$", normal):
        return True
    if re.search(_COMECO + _COMO_ESTA, normal):
        return True
    if dias is not None and re.search(_COMECO + r"(?:minha )?(?:agenda|compromissos)\b|^.{3,40}\b(?:eu )?tenho (?:o que|oque|algo|alguma coisa)$", normal):
        return True
    return dias is not None and bool(re.search(
        _COMECO + r"(?:(?:o que|oque|que|what)\b.*\b(?:tenho|tem|have)\b|tenho\b|tem (?:algo|alguma coisa)\b|(?:eu )?(?:to|estou|vou estar|am i) (?:livre|ocupad[oa]|free|busy)\b)",
        normal))


def _linha(evento: dict, dia: date, locale: str) -> str:
    titulo = evento["titulo"] or t("agenda_sem_titulo")
    if evento["dia_inteiro"]:
        return f"• {t('agenda_dia_todo')}: {titulo}"
    inicio = ferramentas.hora(evento["inicio"], locale) if evento["inicio"].date() == dia else "…"
    fim = ferramentas.hora(evento["fim"], locale) if evento["fim"].date() == dia else "…"
    return f"• {inicio}–{fim} {titulo}"


def formatar(eventos: list[dict], dias: list[date]) -> str:
    """Compromissos agrupados por dia. Dias vazios só aparecem se o pedido foi sobre um dia só."""
    locale = locale_atual()
    blocos, linhas, sobraram = [], 0, 0
    for dia in dias:
        do_dia = eventos_do_dia(eventos, dia)
        if not do_dia:
            continue
        cabem = do_dia[:max(0, MAX_LINHAS - linhas)]
        sobraram += len(do_dia) - len(cabem)
        linhas += len(cabem)
        if cabem:
            blocos.append("\n".join([ferramentas.dia_por_extenso(dia, locale) + ":", *(_linha(e, dia, locale) for e in cabem)]))
    if not blocos:
        if len(dias) == 1:
            return t("agenda_dia_vazio", dia=ferramentas.dia_por_extenso(dias[0], locale))
        return t("agenda_periodo_vazio", de=ferramentas.dia_por_extenso(dias[0], locale),
                 ate=ferramentas.dia_por_extenso(dias[-1], locale))
    if sobraram:
        blocos.append(t("desmarcar_mais_opcoes", qtd=sobraram))
    mostrados = {e["id"]: e for dia in dias for e in eventos_do_dia(eventos, dia)}.values()
    pares = [(a, b) for a in mostrados for b in remarcar_evento.conflitos(a, mostrados) if (a["inicio"], a["id"]) < (b["inicio"], b["id"])]
    if pares:
        nome = lambda e: e["titulo"] or t("agenda_sem_titulo")  # noqa: E731
        blocos.append("\n".join(t("agenda_conflito", a=nome(a), b=nome(b)) for a, b in pares[:3]))
    return "\n\n".join(blocos)


def _procurar_pelo_nome(texto: str, normal: str, dias: list[date] | None, agora: datetime) -> str | None:
    """"Quando é o dentista?", "qual o horário do dentista?", "tem dentista essa semana?".

    None se a pergunta não é sobre um evento da agenda.
    """
    quando = re.search(_COMECO + r"(?:quando|que dia|que horas?|a que horas|quando que|when|what time|what day)"
                       r"(?: que)?(?:(?: vai)? (?:e|eh|sera|ser|vai ser|is)|(?: eu)? tenho(?! que\b)| do i have(?! to\b))\b", normal)
    quando = quando or re.search(_COMECO + r"(?:qual|what)(?: (?:e|eh|sera|is))?(?: (?:o|a|the))? "
                                 r"(?:horario|hora|dia|data|time|date|day) (?:d[aeo]|of)\b", normal)
    quando = quando or re.search(r" (?:e|eh|vai ser|sera) (?:que )?(?:quando|que dia|que horas?)(?: mesmo)?$", normal)
    falta = re.search(_COMECO + r"quant[ao]s?(?: (?:tempo|dias|horas))? (?:falta|faltam)\b", normal)
    quando = quando or falta
    onde = re.search(_COMECO + r"(?:onde|aonde|em que lugar|qual (?:e )?o (?:local|endereco)|where)(?: que)?(?: (?:e|eh|fica|vai ser|sera|is|d[aeo]))\b", normal)
    quando = quando or onde
    # "Tem" só com um período: "tem dentista bom em Vitória?" não é sobre a agenda.
    tenho = "?" in texto and re.search(
        _COMECO + (r"(?:eu )?(?:tenho|do i have)\b" if dias is None else r"(?:eu )?(?:tenho|tem|do i have)\b"), normal)
    if not quando and not tenho:
        return None
    if not google_agenda.conectado():
        return None
    nomes = _nomes(texto) - {"local", "endereco", "lugar", "fica", "aonde", "where"} if onde else _nomes(texto) - ({"quanto", "quantos", "quantas", "tempo", "falta", "faltam"} if falta else set())
    if not nomes:
        return None
    achados = [e for e in google_agenda.listar_eventos(agora) if nomes <= busca_evento.palavras(e["titulo"])]
    fora_do_periodo = False
    if dias is not None:
        no_periodo = [e for e in achados if any(eventos_do_dia([e], d) for d in dias)]
        fora_do_periodo = bool(achados) and not no_periodo
        achados = no_periodo or achados
    if not achados:
        # "Quando é o Natal?" vai para o modelo; "quando é minha prova?" é sobre a agenda.
        return t("agenda_nao_encontrei") if quando and re.search(r"\b(meus?|minhas?|my)\b", normal) else None
    linhas = [f"• {ferramentas.descrever_evento(e, locale_atual())}" for e in achados[:5]]
    if onde and not any(e.get("local") for e in achados):
        linhas.append(t("agenda_sem_local"))
    if len(achados) > 5:
        linhas.append(t("desmarcar_mais_opcoes", qtd=len(achados) - 5))
    return t("agenda_so_em_outro_dia" if fora_do_periodo else "agenda_encontrei") + "\n" + "\n".join(linhas)


_DEPOIS_DE = re.compile(_COMECO + r"(?:o que|oque|que|what)\b.*\b(?:tenho|tem|vem|have)\b.*?\b(?P<lado>depois|antes|after|before) (?:d[aeo] |the )?(?:meu |minha |my )?(?P<evento>.+)$")


def _em_volta_de(normal: str, agora: datetime) -> str | None:
    """"O que tem depois do dentista?": os outros compromissos do mesmo dia. None se ele não está na agenda."""
    m = _DEPOIS_DE.search(normal)
    nomes = _nomes(m["evento"]) if m else set()
    if not nomes or not google_agenda.conectado():
        return None
    meia_noite = datetime.combine(agora.date(), time.min, agora.tzinfo)
    eventos = google_agenda.listar_eventos(meia_noite)
    evento = next((e for e in eventos if nomes <= busca_evento.palavras(e["titulo"]) and e["fim"] > agora and not e["dia_inteiro"]), None)
    if evento is None:
        return None
    dia, depois = evento["inicio"].date(), m["lado"] in ("depois", "after")
    outros = [e for e in eventos_do_dia(eventos, dia) if e["id"] != evento["id"] and not e["dia_inteiro"]
              and (e["inicio"] >= evento["fim"] if depois else e["fim"] <= evento["inicio"])]
    descricao = ferramentas.descrever_evento(evento, locale_atual())
    if not outros:
        return t("agenda_nada_depois" if depois else "agenda_nada_antes", evento=descricao)
    return "\n".join([t("agenda_depois_de" if depois else "agenda_antes_de", evento=descricao), *(_linha(e, dia, locale_atual()) for e in outros)])


def _dias_padrao(normal: str, hoje_: date) -> list[date]:
    """Sem dia dito: "como tá meu dia?" é hoje; o resto, os próximos dias."""
    return [hoje_ + timedelta(days=n) for n in range(1 if re.search(r"\bmeu dia\b", normal) else DIAS_PADRAO)]


def responder(texto: str, agora: datetime) -> str | None:
    """Resposta do chat, ou None se o texto não é uma pergunta sobre a agenda. Levanta google_agenda.ErroAgenda."""
    normal = " ".join(re.findall(r"\w+", busca_evento.normal(texto)))
    if re.search(r"\be ?mails?\b|^(?:o que|que|what) (?:e|is) (?:um|uma|a|an)\b", normal):
        return None
    if em_volta := _em_volta_de(normal, agora):
        return em_volta
    hoje_ = agora.date()
    dias = periodo(texto, hoje_, mes_primeiro=locale_atual() == "en")
    if not _pergunta_geral(texto, normal, dias):
        return _procurar_pelo_nome(texto, normal, dias, agora) if _nomes(texto) else None
    cabecalho = ""
    if dias is None:
        dias = _dias_padrao(normal, hoje_)
        cabecalho = "" if len(dias) == 1 else t("agenda_proximos_dias", n=DIAS_PADRAO) + "\n\n"
    inicio = datetime.combine(dias[0], time.min, agora.tzinfo)
    eventos = google_agenda.listar_eventos(inicio, dias=(dias[-1] - dias[0]).days + 1)
    return cabecalho + formatar(eventos, dias)


def dias_da_pergunta(texto: str, agora: datetime) -> list[date] | None:
    """Os dias de uma pergunta geral ("o que tenho amanhã?"), ou None se ela é sobre um evento só."""
    normal = " ".join(re.findall(r"\w+", busca_evento.normal(texto)))
    dias = periodo(texto, agora.date(), mes_primeiro=locale_atual() == "en")
    if not _pergunta_geral(texto, normal, dias):
        return None
    return dias or _dias_padrao(normal, agora.date())
