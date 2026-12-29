"""
Confere com o pedido da pessoa o evento que o modelo local montou.

O 3B acerta a intenção e a hora, mas erra o dia ("sexta" vira quinta), troca o
nome ("médico" vira "Dentista") e inventa observações. O que está escrito no
pedido vale mais que o que ele entendeu.
"""
import re
from datetime import datetime, timedelta

from app import busca_evento, ferramentas, repeticao

_VERBO = (r"(?:marca|marque|marcar|agenda|agende|agendar|cria|crie|criar|coloca|coloque|colocar|adiciona|adicione|"
          r"adicionar|anota|anote|anotar|bota|bote|botar|p[õo]e|ponha|registra|registre|schedule|book|add|create|set up)")
# Tudo até o verbo do pedido, e o que costuma vir logo depois dele.
_COMANDO = re.compile(
    r"^\W*(?:(?:zane|oi|ol[áa]|por favor|pfv?|pode|poderia|voc[êe]|quero|queria|preciso|gostaria de|que|hey|please|"
    r"can you|could you)\W+)*" + _VERBO + r"\b\W*"
    r"(?:(?:a[íi]|pra mim|para mim|for me|n[ao] (?:minha |meu )?(?:agenda|calend[áa]rio)|"
    r"(?:um |uma |o |a |an? )?(?:novo |nova |new )?(?:evento|compromisso|lembrete|event|reminder|appointment)"
    r"(?: (?:de|do|da|para|pra|chamad[oa]|called|for))?)\W+)*", re.IGNORECASE)

_SEMANA = (r"(?:segunda|ter[çc]a|quarta|quinta|sexta)(?:[- ]feira)?|s[áa]bado|domingo|"
           r"(?:mon|tues|wednes|thurs|fri|satur|sun)day")
_MES = (r"(?:janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro|january|"
        r"february|march|april|may|june|july|august|september|october|november|december)")
_NUMERO = r"(?:\d{1,2}|uma?|dois|duas|tr[êe]s|quatro|cinco|one|two|three)"
_HORA = r"(?:\d{1,2}(?::\d{2}|\s*h(?:oras?)?(?:\d{2})?)?(?:\s*(?:am|pm))?|meio[- ]dia|meia[- ]noite|noon)"
_QUANDO = re.compile(
    r"(?<!\w)(?:"
    r"(?:tod[ao]s? |[ao]s |every |para |pra |em |n[ao] |on |this |next |pr[óo]xim[ao] |est[ea] )*(?:"
    r"(?:o )?dia \d{1,2}(?:/\d{1,2}(?:/\d{2,4})?| de " + _MES + r"(?: de \d{4})?)?|\d{1,2}/\d{1,2}(?:/\d{2,4})?|"
    r"\d{1,2} de " + _MES + r"(?: de \d{4})?|" + _MES + r" \d{1,2}(?:st|nd|rd|th)?|"
    r"depois de amanh[ãa]|amanh[ãa]|hoje|tomorrow|today|" + _SEMANA + r")"
    r"|d?[ao]? ?(?:semana|m[êe]s) que vem|d?[ao]? ?pr[óo]xim[ao] (?:semana|m[êe]s)|que vem|next week"
    r"|(?:daqui a|in) " + _NUMERO + r" (?:dias?|semanas?|days?|weeks?)"
    r"|(?:das?|de|from) " + _HORA + r" (?:[àa]s|at[ée]|a|to) (?:[àa]s )?" + _HORA +
    r"|(?:(?:l[áa] )?pel[ao]s? |[àa]s? |ao |at |das )" + _HORA + r"(?: (?:horas|em ponto))?"
    r"|\d{1,2}(?::\d{2}|\s*h(?:oras?)?(?:\d{2})?)"
    r"|a partir d[aeo]|starting(?: on)?"
    r"|(?:da|de|[àa]|pela) (?:manh[ãa]|tarde|noite)|in the (?:morning|afternoon|evening)"
    r")(?!\w)", re.IGNORECASE)
_PONTAS = re.compile(
    r"^(?:(?:o|a|os|as|um|uma|meu|minha|de|do|da|para|pra|com|e|the|an?|my|for)\s+)+|"
    r"(?:\s+(?:o|a|os|as|um|uma|de|do|da|no|na|em|para|pra|com|e|the|an?|my|for|on|at))+$", re.IGNORECASE)
_SO_VERBO = re.compile(r"\b" + _VERBO + r"\b", re.IGNORECASE)
_VARIOS_DIAS = re.compile(r"\b(?:por|durante|for) \S+ (?:dias|days)\b|\bat[ée] (?!as |às |\d{1,2}(?:h|:))", re.IGNORECASE)


# O fim só vale se a pessoa falou dele: "das 14h às 16h", "por 30 minutos", "até as 18h".
_FALA_DO_FIM = re.compile(
    r"\b(?:at[ée]|until|till|durante|dura(?:ndo|[çc][ãa]o)?|for|termina\w*|acaba\w*|ends?|minut\w+|min|meia hora|half an hour)\b"
    r"|\b(?:por|de|com) (?:\d+|uma|duas|tr[êe]s) ?h(?:oras?)?\b|\b\d+ ?-?hours?\b"
    r"|(?<!dia )(?<!/)\b\d{1,2}(?::\d{2}|\s*h(?:oras?)?(?:\d{2})?)?(?:\s*[ap]m)?\s*(?:[àa]s|a|ao|to|-|–|e)\s*(?:\d{1,2}|meio|meia|noon)", re.IGNORECASE)


def titulo_do_pedido(texto: str) -> str | None:
    """"marca médico amanhã às 9h" -> "Médico". None se não dá para tirar um nome do pedido."""
    comando = _COMANDO.match(texto)
    if not comando:
        return None
    resto = re.sub(r"[\s,;.!?]+", " ", _QUANDO.sub(" ", texto[comando.end():])).strip()
    anterior = None
    while resto != anterior:
        anterior, resto = resto, _PONTAS.sub("", resto).strip(" -")
    if not busca_evento.palavras(resto):
        return None
    return resto[0].upper() + resto[1:]


def _titulo(do_modelo, texto: str):
    nome = do_modelo if isinstance(do_modelo, str) else ""
    do_pedido = titulo_do_pedido(texto)
    if not do_pedido:
        return do_modelo
    palavras = busca_evento.palavras(nome)
    # O nome do modelo costuma vir mais arrumado ("Reunião com o João"): fica,
    # desde que só use palavras do pedido e não repita o "marque".
    if palavras and palavras <= busca_evento.palavras(do_pedido) and not _SO_VERBO.search(nome):
        nome = nome.strip()
        return nome[0].upper() + nome[1:]
    return do_pedido


def _datas(argumentos: dict, texto: str, agora: datetime, mes_primeiro: bool) -> dict:
    dias = busca_evento.dias_no_texto(texto, agora.date(), mes_primeiro, para_marcar=True)
    inicio = ferramentas.data_do_modelo(argumentos.get("inicio"), agora)
    if not dias or inicio is None:
        return {}
    if len(dias) > 1:
        # Dois dias no pedido: só o modelo pode dizer qual é o início, e só se for um deles.
        return {} if inicio.date() in dias else {"inicio": None}
    (dia,) = dias
    certo = datetime.combine(dia, inicio.timetz())
    novo = {"inicio": certo.isoformat()}
    fim = ferramentas.data_do_modelo(argumentos.get("fim"), agora)
    if fim is not None:
        if _VARIOS_DIAS.search(texto):
            fim += certo - inicio
        else:
            fim = datetime.combine(dia, fim.timetz())
            if fim < certo:  # passa da meia-noite
                fim += timedelta(days=1)
        novo["fim"] = fim.isoformat() if fim > certo else None
    return novo


def _datas_da_serie(argumentos: dict, rep: dict, agora: datetime, mes_primeiro: bool) -> dict:
    """O modelo só diz a hora; o primeiro dia e a regra vêm do pedido."""
    inicio = ferramentas.data_do_modelo(argumentos.get("inicio"), agora)
    if inicio is None:
        return {}
    dia = repeticao.primeiro_dia(rep, inicio.time(), agora, mes_primeiro)
    if dia is None:
        return {"inicio": None}
    certo = datetime.combine(dia, inicio.timetz())
    fim = ferramentas.data_do_modelo(argumentos.get("fim"), agora)
    # Um fim em outro dia é o fim da série, não do evento.
    fim = datetime.combine(dia, fim.timetz()) if fim else None
    return {"inicio": certo.isoformat(), "fim": fim.isoformat() if fim and fim > certo else None,
            "repeticao": [rep["regra"]], "fuso": repeticao.fuso_local(agora)}


def corrigir(argumentos: dict, texto: str, agora: datetime, mes_primeiro: bool = False) -> dict:
    """Devolve os argumentos com o dia e o nome do pedido, sem local nem observação inventados."""
    # A repetição só vem do pedido lido por código, nunca do modelo.
    argumentos = {k: v for k, v in argumentos.items() if k not in ("repeticao", "fuso")}
    rep = repeticao.ler(texto, agora)
    if not _FALA_DO_FIM.search(texto) and not _VARIOS_DIAS.search(texto) and len(busca_evento.dias_no_texto(texto, agora.date(), mes_primeiro, para_marcar=True) or ()) < 2:
        argumentos.pop("fim", None)  # o modelo inventava eventos de 5 minutos
    datas = _datas_da_serie(argumentos, rep, agora, mes_primeiro) if rep else _datas(argumentos, texto, agora, mes_primeiro)
    corrigidos = {**argumentos, **datas}
    corrigidos["titulo"] = _titulo(argumentos.get("titulo"), rep["resto"] if rep else texto)
    ditas = busca_evento.palavras(texto)
    do_titulo = busca_evento.palavras(str(corrigidos["titulo"] or ""))
    for campo in ("local", "descricao"):
        palavras = busca_evento.palavras(str(argumentos.get(campo) or ""))
        if not palavras <= ditas or (campo == "descricao" and palavras <= do_titulo | ditas & {"marca", "marque", "agende"}):
            corrigidos.pop(campo, None)
    return corrigidos
