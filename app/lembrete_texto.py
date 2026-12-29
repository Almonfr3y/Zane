"""
Entende, por código, um pedido de lembrete: o que lembrar e quando.

Puro. A data e a hora são tiradas do começo e do fim da frase ("amanhã de ligar
para a Ana às 15h"); o que sobra é o texto do lembrete. O que não dá para
entender fica no texto, nunca vira uma data inventada.
"""
import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app import busca_evento

HORA_SEM_HORARIO = time(9, 0)  # "me lembra sexta" avisa às 9h
_HORA_DO_PERIODO = {"cedo": time(8, 0), "manha": time(9, 0), "tarde": time(14, 0), "noite": time(20, 0),
                    "morning": time(9, 0), "afternoon": time(14, 0), "evening": time(20, 0), "night": time(20, 0)}
_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "dez": 10, "quinze": 15,
        "vinte": 20, "trinta": 30, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "five": 5, "ten": 10}

_SEMANA = "|".join(busca_evento._DIAS)
_MES = "|".join(busca_evento._MESES)
_N = r"(?:\d{1,3}|" + "|".join(sorted(_NUM, key=len, reverse=True)) + ")"
_PERIODO = r"(?:(?:de|da|pela|a|na|in the|at) )?(?P<periodo>manha|tarde|noite|morning|afternoon|evening|night)"

_PADROES = {
    "repete": (
        r"(?:de segunda a sexta(?:-feira)?|(?:todo|em todo) dia util|(?:todos os |nos )?dias uteis|every weekday)",
        r"(?:todo dia|todo mes(?:,)?(?: no)? dia|todo mes no dia) (?P<dia_mes>\d{1,2})(?: do mes)?(?!\d|\s*h|:)",
        r"(?:todo dia|todos os dias|diariamente|every ?day|daily)",
        rf"(?:todas? (?:as )?|todos? (?:os )?|every )(?P<semanais>(?:{_SEMANA})s?(?:-feiras?)?"
        rf"(?:(?:, | e | and |, e )(?:{_SEMANA})s?(?:-feiras?)?)*)",
    ),
    "daqui": (
        r"(?:daqui a|daqui|dentro de|em|in) (?P<meia>meia hora|half an hour)",
        rf"(?:daqui a|daqui|dentro de|em|in) (?P<qtd>{_N}) ?(?P<unidade>minutos?|min|horas?|hours?|hrs?|h|minutes?)(?P<e_meia> e meia)?",
    ),
    "hora": (
        r"(?:das|de|from) (?P<h>\d{1,2})(?::(?P<m>\d{2})|(?P<marca> ?h(?:oras?|rs?|s)?)(?P<m2>[0-5]\d)?)? "
        r"(?:as|ate as|ate|to|until) \d{1,2}(?::\d{2}| ?h(?:oras?|rs?|s)?(?:[0-5]\d)?)",
        r"(?:(?:para|pra|ate) )?(?:(?:as|ao|a|at) )?(?P<nome>meio[- ]dia|meia[- ]noite|noon|midnight)(?P<meia_h> e meia)?",
        r"(?:(?:para|pra|ate|la) )?(?:(?:as|pelas|pras|at) )?(?P<h>\d{1,2})(?::(?P<m>\d{2})|(?P<marca> ?h(?:oras?|rs?|s)?)(?: ?(?P<m2>[0-5]\d))?)"
        r"(?P<meia_h2> e meia)?(?: ?(?P<ampm>am|pm))?",
        r"(?:(?:para|pra|ate|la) )?(?:as|pelas|pras|at) (?P<h3>\d{1,2})(?P<meia_h3> e meia)?(?: ?(?P<ampm3>am|pm))?",
        r"(?P<h4>\d{1,2}) ?(?P<ampm4>am|pm)",
    ),
    "periodo": (_PERIODO, r"(?<=amanha )(?P<periodo>cedo)"),
    "dia": (
        r"(?:(?:para|pra|ate) )?(?:hoje|depois de amanha|amanha|today|day after tomorrow|tomorrow)",
        rf"(?:(?:para|pra|ate) )?(?:(?:n?a|no|n?ess[ae]|n?est[ae]|on|this) )?(?:(?:proxim[ao]|next) )?(?:{_SEMANA})(?:-feira| feira)?"
        r"(?: que vem| da semana que vem| next week)?",
        rf"(?:(?:para|pra|ate) )?(?:(?:no|o|on) )?(?:dia )?\d{{1,2}}(?:o|st|nd|rd|th)? (?:de |of )?(?:{_MES})(?:,? (?:de )?\d{{4}})?",
        rf"(?:on )?(?:{_MES}) \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?",
        r"(?:(?:para|pra|ate) )?(?:(?:no|o|em|on) )?(?:dia )?\d{1,2}/\d{1,2}(?:/\d{2,4})?",
        r"(?:(?:para|pra|ate) )?(?:(?:no|o) )?dia \d{1,2}(?: d[oe] (?:mes que vem|proximo mes))?",
        rf"(?:daqui a|daqui|dentro de|em|in) (?P<qtd_dias>{_N}) (?P<unidade_dias>dias?|semanas?|days?|weeks?)",
        r"(?:(?:para|pra|para o|pro|n[oa]) )?(?P<vaga>(?:fim|final) de semana|semana que vem|proxima semana|mes que vem|proximo mes|weekend|next week|next month)",
    ),
}
_FIM = {tipo: [re.compile(rf"(?:^|(?<=[\s,;(])){p}[\s.,;!?)]*$") for p in ps] for tipo, ps in _PADROES.items()}
_INICIO = {tipo: [re.compile(rf"^{p}(?![\w/]|:\d)[\s,;:]*") for p in ps] for tipo, ps in _PADROES.items()}
# No meio da frase, só o que não deixa dúvida.
_MEIO = {
    "dia": re.compile(r"(?<!\bde )(?<!\bdo )\b(?:hoje|depois de amanha|amanha|today|tomorrow)\b"),
    "hora": re.compile(r"\b(?:as|at) (?P<h>\d{1,2})(?::(?P<m>\d{2})|(?P<marca> ?h(?:oras?)?)(?P<m2>[0-5]\d)?)(?![\w:])"),
}
# Repetições que ainda não existem: melhor dizer do que guardar pela metade.
_OUTRA_REPETICAO = re.compile(
    rf"\bde {_N} em {_N} (?:minutos?|horas?|dias?|semanas?|mes(?:es)?)\b|\b(?:a cada|every) {_N} (?:minut\w+|horas?|hours?|dias?|days?|semanas?|weeks?|mes(?:es)?|months?)\b|"
    r"\b(?:toda hora|toda semana|todo mes|todo ano|semanalmente|mensalmente|anualmente|(?:uma|duas|tres|\d+) ?(?:vez|vezes|x) (?:por|ao|na|no|a) (?:dia|semana|mes|ano))\b(?! dia| no dia)")
# "de 2 em 2 horas", "a cada 3 dias", com ou sem "das 8h às 20h".
_UN = r"(?P<un>minutos?|min|horas?|h|dias?|semanas?|minutes?|hours?|days?|weeks?)\b"
_INTERVALO = re.compile(rf"\b(?:de (?P<a>{_N}) em (?P<b>{_N}) ?{_UN}|(?:a cada|every) (?P<c>{_N}) ?{_UN.replace('<un>', '<un2>')}|(?P<toda>toda hora|a cada hora|de hora em hora|every hour)\b|(?P<alternado>dia sim,? (?:e )?(?:outro|dia) nao|(?:em )?dias alternados|every other day)\b"
    r"|(?P<meia>(?:de meia em|a cada) meia hora)\b|de (?P<barra>\d{1,2}) ?/ ?(?P=barra) ?h(?:oras?|s)?\b)")
_JANELA = re.compile(r"\b(?:(?:entre|das|de|from|between) (?:as )?)(?P<h1>\d{1,2})(?::(?P<m1>\d{2})|h(?P<m1b>[0-5]\d)?)? ?"
                     r"(?:e|as|ate as|ate|to|and|until) (?:as )?(?P<h2>\d{1,2})(?::(?P<m2>\d{2})|h(?P<m2b>[0-5]\d)?)?(?![\w/:])")
MENOR_INTERVALO = 10  # minutos
# "a reunião de sexta": é o dia do lembrete, mas também faz parte do nome.
_PARTE_DO_NOME = re.compile(r"\b(?:de|do|da|das|dos)\s+$")


@dataclass
class Quando:
    momento: datetime | None = None
    tem_hora: bool = False
    repete: str | None = None       # "dia" | "uteis" | "semana:0,2" | "mes:5"
    erro: str | None = None         # chave i18n
    avisar: bool = True


def mesma_forma(texto: str) -> str:
    """Minúsculas e sem acento, com o mesmo comprimento do texto (para cortar o original pela posição)."""
    def simples(c: str) -> str:
        base = [x for x in unicodedata.normalize("NFKD", c.lower()) if not unicodedata.combining(x)]
        return base[0] if base else " "
    return "".join(simples(c) for c in texto)


def limpar(texto: str) -> str:
    return " ".join(unicodedata.normalize("NFC", texto or "").split())


def _slot(tipo: str) -> str:
    return "hora" if tipo == "daqui" else tipo


def outra_repeticao(texto: str) -> bool:
    return bool(_OUTRA_REPETICAO.search(mesma_forma(texto)))


def separar(texto: str, dia_no_nome: bool = False) -> tuple[str, dict]:
    """(texto sem a parte de quando, {tipo: match}). O texto original deve vir de limpar().

    `dia_no_nome`: em "a prova de quinta", sem mais nada dito, a quinta vale como data.
    """
    achados: dict[str, re.Match] = {}

    def cabe(tipo: str) -> bool:
        if tipo in achados:
            return False
        if tipo == "daqui":
            return not achados
        if "daqui" in achados:
            return False
        # Com repetição, só falta a hora.
        return not ({tipo, *achados} >= {"dia", "repete"})

    mudou = True
    while mudou and texto:
        mudou = False
        forma = mesma_forma(texto)
        for tipo, padroes in _FIM.items():
            if not cabe(tipo):
                continue
            m = next((m for p in padroes if (m := p.search(forma))), None)
            if not m:
                continue
            antes = _PARTE_DO_NOME.sub("", forma[:m.start()])
            if tipo == "dia" and antes != forma[:m.start()] and any(p.search(antes) for p in _FIM["hora"]):
                achados[tipo] = m  # "às 15h de amanhã"
                texto = texto[:len(antes)].rstrip(" ,;")
                mudou = True
                break
            if _PARTE_DO_NOME.search(forma[:m.start()]) and tipo in ("dia", "hora", "periodo"):
                # Sem mais nada dito, "a conta do dia 5" é só o nome da conta.
                if tipo == "dia" and not achados and not dia_no_nome or tipo == "periodo":
                    continue
                achados[tipo] = m
                return texto.strip(" ,;:.!?"), _do_comeco(texto, achados, cabe)[1]
            achados[tipo] = m
            texto = texto[:m.start()].rstrip(" ,;")
            mudou = True
            break
    texto, achados = _do_comeco(texto, achados, cabe)
    for tipo, padrao in _MEIO.items():
        if cabe(tipo) and (m := padrao.search(mesma_forma(texto))):
            achados[tipo] = m
            texto = limpar(texto[:m.start()] + " " + texto[m.end():])
    return texto.strip(" ,;:.!?"), achados


def _do_comeco(texto: str, achados: dict, cabe) -> tuple[str, dict]:
    mudou = True
    while mudou and texto:
        mudou = False
        forma = mesma_forma(texto)
        for tipo, padroes in _INICIO.items():
            m = next((m for p in padroes if (m := p.match(forma))), None) if cabe(tipo) else None
            if m:
                achados[tipo] = m
                texto = texto[m.end():]
                mudou = True
                break
    return texto, achados


def _numero(escrito: str) -> int:
    return _NUM[escrito] if escrito in _NUM else int(escrito)


def _ler_hora(m: re.Match, periodo: str | None) -> tuple[time, bool] | None:
    """(hora, dúvida entre manhã e tarde), ou None se não existe."""
    g = m.groupdict()
    if g.get("nome"):
        base = 12 if g["nome"] in ("meio-dia", "meio dia", "noon") else 0
        return time(base, 30 if g.get("meia_h") else 0), False
    escrita = g.get("h") or g.get("h3") or g.get("h4")
    h = int(escrita)
    minuto = int(g.get("m") or g.get("m2") or (30 if g.get("meia_h2") or g.get("meia_h3") else 0))
    if h > 23 or minuto > 59:
        return None
    ampm = g.get("ampm") or g.get("ampm3") or g.get("ampm4")
    if ampm == "pm" or periodo in ("tarde", "noite", "afternoon", "evening", "night"):
        if periodo in ("noite", "night") and h == 12:
            return time(0, minuto), False
        return time(h + 12 if h < 12 else h, minuto), False
    if ampm == "am" or periodo in ("manha", "morning"):
        return time(0 if h == 12 else h, minuto), False
    if escrita.startswith("0") or h == 0 or h > 11:
        return time(h, minuto), False
    if g.get("m") or g.get("marca"):
        # "às 8h" é de manhã, mas ninguém pede "às 3h" querendo a madrugada.
        return time(h + 12 if h < 6 else h, minuto), False
    return time(h, minuto), True


def proxima(repete: str, hora: time, depois_de: datetime) -> datetime:
    """A primeira ocorrência depois de `depois_de`, sempre no horário local."""
    tipo, _, valor = repete.partition(":")
    dia = depois_de.date()
    for n in range(0, 400):
        d = dia + timedelta(days=n)
        if tipo == "uteis" and d.weekday() > 4:
            continue
        if tipo == "semana" and str(d.weekday()) not in valor.split(","):
            continue
        # "Todo dia 31": nos meses mais curtos, vale o último dia.
        if tipo == "mes" and d.day != min(int(valor), calendar.monthrange(d.year, d.month)[1]):
            continue
        momento = no_fuso(datetime.combine(d, hora), depois_de)
        if momento > depois_de:
            return momento
    raise ValueError(repete)


def intervalo(texto: str) -> tuple[str, str | None, str | None]:
    """Tira "de 2 em 2 horas (das 8h às 20h)" do texto: (resto, repete, chave do erro).

    O repete fica "cada:120" ou, com a janela do dia em minutos, "cada:120:480-1200".
    """
    forma = mesma_forma(texto)
    m = _INTERVALO.search(forma)
    if not m or m["a"] and _numero(m["a"]) != _numero(m["b"]):
        return texto, None, None
    # "De hora em hora até as 18h": não disse quando começa nem se é só hoje.
    if re.search(r"\bate (?:as )?\d", forma) and not _JANELA.search(forma):
        return texto, None, "lembrete_repeticao"
    un = "d" if m["alternado"] else (m["un"] or m["un2"] or "hora")[0]
    minutos = 30 if m["meia"] else _numero(m["a"] or m["c"] or m["barra"] or ("2" if m["alternado"] else "1")) * {"m": 1, "h": 60, "d": 1440, "s": 10080, "w": 10080}[un]
    if minutos < MENOR_INTERVALO:
        return texto, None, "lembrete_intervalo_curto"
    resto = limpar(texto[:m.start()] + " " + texto[m.end():])
    repete = f"cada:{minutos}"
    if minutos < 1440 and (j := _JANELA.search(mesma_forma(resto))):
        de, ate = (int(j["h" + n]) * 60 + int(j["m" + n] or j[f"m{n}b"] or 0) for n in "12")
        if not de < ate < 1440 or ate - de < minutos:
            return texto, None, "lembrete_hora_invalida"
        repete += f":{de}-{ate}"
        resto = limpar(resto[:j.start()] + " " + resto[j.end():])
    # "a partir das 8h": o "às 8h" que sobra diz quando começa.
    resto = re.sub(r"(?i)\b(?:a partir|começando|comecando|starting) (?:d?[aà]s|at) ", "às ", resto)
    resto = re.sub(r"(?i)\ba partir d[eao] (?=amanh|hoje|segunda|ter|qua|qui|sex|s[áa]b|dom|dia \d|\d)", "", resto)
    return resto.strip(" ,"), repete, None


def proxima_do_intervalo(repete: str, atual: datetime, depois_de: datetime) -> datetime:
    """A próxima vez depois de `depois_de`, contando de `atual` (tomar às 14h20 não atrasa o das 22h)."""
    partes = repete.split(":")
    passo = int(partes[1])
    if len(partes) == 3:
        de, ate = (int(x) for x in partes[2].split("-"))
        for n in range(3):
            dia = datetime.combine(depois_de.date() + timedelta(days=n), time())
            for minuto in range(de, ate + 1, passo):
                momento = no_fuso(dia + timedelta(minutes=minuto), depois_de)
                if momento > depois_de:
                    return momento
    if passo % 1440 == 0:  # de tantos em tantos dias: sempre na mesma hora do relógio
        vezes = max(1, (depois_de.date() - atual.date()).days // (passo // 1440))
        while True:
            momento = no_fuso(atual.replace(tzinfo=None) + timedelta(minutes=passo * vezes), depois_de)
            if momento > depois_de:
                return momento
            vezes += 1
    vezes = max(1, int((depois_de - atual) / timedelta(minutes=passo)) + 1)
    return atual + timedelta(minutes=passo * vezes)


def no_fuso(ingenuo: datetime, referencia: datetime) -> datetime:
    """Hora de parede no fuso da pessoa. Com fuso fixo vindo do sistema, refaz a conta para aquele dia."""
    if referencia.utcoffset() == referencia.replace(tzinfo=None).astimezone().utcoffset():
        return ingenuo.astimezone()
    return ingenuo.replace(tzinfo=referencia.tzinfo)


def _dia(m: re.Match, hoje: date, mes_primeiro: bool) -> date | None:
    g = m.groupdict()
    if g.get("qtd_dias"):
        return hoje + timedelta(days=_numero(g["qtd_dias"]) * (7 if g["unidade_dias"][0] in "sw" else 1))
    segunda = hoje - timedelta(days=hoje.weekday())
    if g.get("vaga"):
        if "mes" in g["vaga"] or "month" in g["vaga"]:
            return (hoje.replace(day=1) + timedelta(days=32)).replace(day=1)
        if "fi" in g["vaga"] or g["vaga"] == "weekend":
            return max(hoje, segunda + timedelta(days=5))
        return segunda + timedelta(days=7)
    dias = busca_evento.dias_no_texto(m.group(0).replace("-feira", ""), hoje, mes_primeiro, para_marcar=True)
    return min(dias) if dias else None


def quando(achados: dict, agora: datetime, mes_primeiro: bool = False) -> Quando:
    """Junta o que foi dito num momento só. Sem nada dito, `momento` é None."""
    if not achados:
        return Quando()
    if "daqui" in achados:
        g = achados["daqui"].groupdict()
        if g.get("meia"):
            minutos = 30
        else:
            minutos = _numero(g["qtd"]) * (60 if g["unidade"][0] == "h" else 1)
            minutos += (30 if g["unidade"][0] == "h" else 0) if g.get("e_meia") else 0
        if not minutos:
            return Quando(erro="lembrete_hora_invalida")
        return Quando((agora + timedelta(minutes=minutos)).replace(microsecond=0), True)

    periodo = achados["periodo"].group("periodo") if "periodo" in achados else None
    duvida = False
    hora = None
    if "hora" in achados:
        lida = _ler_hora(achados["hora"], periodo)
        if lida is None:
            return Quando(erro="lembrete_hora_invalida")
        hora, duvida = lida
    elif periodo:
        hora = _HORA_DO_PERIODO[periodo]
    tem_hora = hora is not None

    if "repete" in achados:
        m = achados["repete"]
        g = m.groupdict()
        if g.get("dia_mes"):
            if not 1 <= int(g["dia_mes"]) <= 31:
                return Quando(erro="lembrete_data_invalida")
            repete = f"mes:{int(g['dia_mes'])}"
        elif g.get("semanais"):
            dias = {busca_evento._DIAS[d] for d in re.findall(_SEMANA, g["semanais"])}
            repete = "semana:" + ",".join(str(d) for d in sorted(dias))
        else:
            repete = "uteis" if re.search(r"ute?i|segunda|weekday", m.group(0)) else "dia"
        if duvida and hora.hour < 6:
            hora = hora.replace(hour=hora.hour + 12)
        return Quando(proxima(repete, hora or HORA_SEM_HORARIO, agora), tem_hora, repete)

    if "dia" in achados:
        dia = _dia(achados["dia"], agora.date(), mes_primeiro)
        if dia is None:
            return Quando(erro="lembrete_data_invalida")
        momento = no_fuso(datetime.combine(dia, hora or HORA_SEM_HORARIO), agora)
        if duvida and (hora.hour < 6 or momento <= agora):
            momento = no_fuso(datetime.combine(dia, hora.replace(hour=hora.hour + 12)), agora)
        if momento > agora:
            return Quando(momento, tem_hora)
        if dia == agora.date() and not tem_hora:
            return Quando(momento, False, avisar=False)  # "hoje", depois das 9h: fica na lista de hoje
        return Quando(erro="lembrete_ja_passou")

    # Só a hora: a próxima vez que o relógio marcar. "Às 8" pode ser 8h ou 20h: vale a mais próxima.
    horas = [hora] + ([hora.replace(hour=hora.hour + 12)] if duvida else [])
    horas = [h for h in horas if not duvida or h.hour >= 6]
    return Quando(min(proxima("dia", h, agora) for h in horas), True)
