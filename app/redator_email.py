"""
Escreve o rascunho de um e-mail com o motor de IA (local; o Claude só com o aceite de privacidade).

É uma chamada à parte, com instrução própria: escrevendo dentro da chamada de
ferramenta, com a data e o resto do chat no contexto, o modelo de 3B inventava
horários e mudava o sentido do pedido.

O que dá para resolver por código não depende do modelo: "envie este texto"
vai palavra por palavra, a assinatura usa o nome configurado, e um pedido sem
assunto vira pergunta (senão ele inventa um conteúdo).
"""
import os
import re
import threading
import time

from app import busca_evento, config, ferramentas, i18n, motor_ia, self_improvement
from app.erros_motor import ErroMotorIA

ESQUEMA = {
    "type": "object",
    "properties": {"assunto": {"type": "string"}, "corpo": {"type": "string"}},
    "required": ["assunto", "corpo"],
}
ESQUEMA_ASSUNTO = {"type": "object", "properties": {"assunto": {"type": "string"}}, "required": ["assunto"]}
OPCOES = {"temperature": 0.2, "num_predict": 1024, "num_ctx": 8192}
OPCOES_DE_NOVO = {**OPCOES, "temperature": 0.6}

VALIDADE_S = 3600
_MAX_LEMBRADOS = 20

_RE_LINHA_SO_DE_ASSINATURA = re.compile(
    r"^\W*\[?\s*(?:o\s+)?(?:(?:seu|meu)\s+nome|nome|(?:your|my)\s+name|name)[^\]\n]{0,20}\]?\W*$", re.IGNORECASE)
_RE_DESPEDIDA = re.compile(
    r"^(?:atenciosamente|cordialmente|respeitosamente|grat[oa]|(?:um )?(?:grande )?abra[çc]os?|att|at[ée] (?:logo|mais|breve)|"
    r"(?:muito )?obrigad[oa]|(?:best|kind|warm)?\s*regards|best|thanks|thank you|sincerely|cheers)\W*$", re.IGNORECASE)

_NOME = r"(?:(?:[Pp]rof|[Dd]r|[Ss]r)\w*\.? )?[A-ZÀ-Ý][\w'-]*(?: [A-ZÀ-Ý][\w'-]*){0,3}"
# "Olá Ana, Vou atrasar" e "Olá, Ana. Vou atrasar": o texto começa em outro parágrafo.
_RE_SAUDACAO_COLADA = re.compile(
    # (?>…): casou "Olá, Ana.", não volta atrás para ficar só com "Olá,".
    r"^((?>(?i:ol[áa]|oi|bom dia|boa tarde|boa noite|prezad[oa]s?|car[oa]s?|hi|hello|dear|good (?:morning|afternoon))"
    rf"(?:,? (?:[a-zà-ÿ]+ )?{_NOME})?[,.!:]))(?:[ \t]+|[ \t]*\n)(?=[^\sa-zà-ÿ])")
_RE_DESPEDIDA_COLADA = re.compile(
    r"(?:(?<=[.!?])[ \t]*\n?|\n+)((?:atenciosamente|cordialmente|abra[çc]os?|best regards|kind regards|sincerely)[,.]?)"
    r"[ \t]*\n*([^\n]{0,40})$", re.IGNORECASE)

# O pedido fala do próprio Zane (já sem o "Zane, você pode" do começo).
_RE_SOBRE_O_ZANE = re.compile(
    r"\bquem (?:e |eh )?(?:voce|vc|tu)\b|\b(?:sobre|apresentando|apresenta|apresente) (?:a )?(?:voce|vc|si mesmo)\b|"
    r"\bo que (?:voce|vc) (?:e|eh|faz|consegue|sabe)\b|\bse apresent\w+\b|\bapresente se\b|\b(?:voce|vc) (?:e|eh) (?:o )?(?:meu|minha|um|uma)\b|"
    r"\bwho you are\b|\bwhat you (?:do|are|can)\b|\babout yourself\b|\bintroduc\w+ yourself\b")
_RE_VOCATIVO = re.compile(r"^(?:(?:oi|ola|hey|por favor|please|voce|vc|pode|poderia|consegue|can|could|you) )*")

_NOME_DE_TEXTO = r"(?:texto|mensagem|resposta|conteudo|paragrafo|text|message|answer)"
_RE_ESTE_TEXTO = re.compile(
    rf"\b(?:es[st][ea]|d?es[st][ea]|o seguinte|a seguinte|seu|sua|o ultimo|a ultima|this|that|the following|your|the last) (?:mesm[oa] |ultim[oa] )?{_NOME_DE_TEXTO}\b|"
    r"\b(?:envi|mand|encaminh)\w* (?:isso|isto)\b|\b(?:send|forward) (?:this|that|it)\b|\bo que (?:voce|vc) (?:escreveu|disse|respondeu)\b")
_COMANDO = set(
    "escreva escreve escrever manda mande mandar envia envie enviar encaminha encaminhe faz faca fazer cria crie criar "
    "gera gere gerar redija redige email emails mail mensagem texto novo nova zane quero gostaria poderia pode "
    "consegue voce vc ela ele eles elas write send make create an new message could would want like".split())

_trava = threading.Lock()
_ultimos: dict[str, tuple[float, dict]] = {}


class FaltaConteudo(Exception):
    """O pedido não diz o que escrever. `chave` é a pergunta a fazer (i18n)."""

    def __init__(self, chave: str):
        super().__init__(chave)
        self.chave = chave


def lembrar(conversation_id: str, email: dict) -> None:
    """Guarda o último rascunho da conversa, só na memória do processo, para "envie este texto para…"."""
    agora = time.monotonic()
    with _trava:
        for c in [c for c, (quando, _) in _ultimos.items() if agora - quando > VALIDADE_S]:
            del _ultimos[c]
        _ultimos.pop(conversation_id, None)
        _ultimos[conversation_id] = (agora, {"assunto": email["assunto"], "corpo": email["corpo"]})
        while len(_ultimos) > _MAX_LEMBRADOS:
            del _ultimos[next(iter(_ultimos))]


def esquecer(conversation_id: str) -> None:
    with _trava:
        _ultimos.pop(conversation_id, None)


def _ultimo(conversation_id: str | None) -> dict | None:
    with _trava:
        quando, email = _ultimos.get(conversation_id, (0, None))
    return email if email and time.monotonic() - quando <= VALIDADE_S else None


def _normal(texto: str) -> str:
    return " ".join(re.findall(r"\w+", busca_evento.normal(ferramentas.RE_ENDERECO.sub(" ", texto))))


def _precisa_das_anteriores(texto: str) -> bool:
    """O pedido não se explica sozinho: só o endereço, sem endereço, ou "responde isso pra ele"."""
    if not ferramentas.enderecos_em(texto):
        return True
    resto = ferramentas.RE_ENDERECO.sub(" ", texto)
    return len(re.findall(r"\w+", resto)) < 4 or self_improvement.depende_da_anterior(texto)


def _tem_o_que_dizer(texto: str) -> bool:
    return bool(busca_evento.palavras(ferramentas.RE_ENDERECO.sub(" ", texto)) - _COMANDO)


def _texto_colado(texto: str) -> str | None:
    """O texto que a pessoa já escreveu no pedido: entre aspas, depois de ":" ou nas linhas de baixo."""
    aspas = re.search(r"[\"“”«]([^\"“”»]{3,})[\"”“»]", texto, re.DOTALL)
    if aspas:
        return aspas.group(1).strip()
    dois_pontos = re.search(r":\s+(\S.*)$|:\n(.*)$", texto, re.DOTALL)
    if dois_pontos:
        colado = (dois_pontos.group(1) or dois_pontos.group(2) or "").strip()
        if len(colado.split()) >= 2:
            return colado
    _, quebra, resto = texto.strip().partition("\n")
    return resto.strip() if quebra and len(resto.split()) >= 2 else None


def _texto_pronto(texto: str, historico: list[dict], conversation_id: str | None) -> dict | None:
    """"Envie este texto para…": devolve {"corpo", "assunto"?} sem mudar uma palavra. None = é para escrever."""
    primeira_linha = re.split(r"[:\n\"“«]", texto, maxsplit=1)[0]
    if not _RE_ESTE_TEXTO.search(_normal(primeira_linha)):
        return None
    colado = _texto_colado(texto)
    if colado:
        return {"corpo": colado}
    ultima = next((m["content"] for m in reversed(historico) if m["role"] == "zane"), "")
    rascunho = _ultimo(conversation_id)
    avisos_de_rascunho = ("email_conferir", "email_enviado", "email_confirmar_no_cartao")
    prefixos = [i18n.t(c, para="\0").split("\0")[0] for c in avisos_de_rascunho]
    if rascunho and any(ultima.startswith(p) for p in prefixos):
        return dict(rascunho)
    # Resumo de e-mails e agenda ficam fora do histórico: ali só há um aviso entre parênteses.
    if not ultima or ultima.startswith("(") or any(ultima.startswith(p) for p in prefixos):
        raise FaltaConteudo("email_qual_texto")
    return {"corpo": ultima}


def _assunto_para(corpo: str) -> str:
    try:
        dados = motor_ia.adaptador_para_emails().perguntar_json(corpo[:2000], i18n.t("redator_system_assunto"), ESQUEMA_ASSUNTO, OPCOES)
        assunto = " ".join(str(dados.get("assunto") or "").split())
    except ErroMotorIA:
        assunto = ""
    return assunto or " ".join(corpo.split()[:8])


def _exemplos(numeros, **nomes) -> list[dict]:
    exemplos = []
    for n in numeros:
        exemplos.append({"role": "user", "content": i18n.t(f"redator_exemplo_{n}_pedido")})
        resposta = i18n.t(f"redator_exemplo_{n}_resposta")
        for chave, valor in nomes.items():  # a resposta é JSON: as chaves dela não podem passar por format()
            resposta = resposta.replace(f"<{chave}>", valor)
        exemplos.append({"role": "assistant", "content": resposta})
    return exemplos


def _assinar(corpo: str, nome: str) -> str:
    """Separa saudação e despedida, tira a linha "[Seu nome]" do fim e assina com o nome configurado, se houver."""
    corpo = _RE_SAUDACAO_COLADA.sub(r"\1\n\n", corpo.strip(), count=1)
    corpo = _RE_DESPEDIDA_COLADA.sub(r"\n\n\1\n\2", corpo)
    linhas = corpo.strip().splitlines()
    while linhas and (not linhas[-1].strip() or _RE_LINHA_SO_DE_ASSINATURA.match(linhas[-1].strip())):
        linhas.pop()
    corpo = "\n".join(linhas).strip()
    if not nome or not corpo:
        return corpo
    ultima = linhas[-1].strip()
    if busca_evento.normal(ultima).strip(" .,!") in (busca_evento.normal(nome), busca_evento.normal(nome.split()[0])):
        return corpo
    return f"{corpo}\n{nome}" if _RE_DESPEDIDA.match(ultima) else f"{corpo}\n\n{nome}"


def escrever(texto: str, historico: list[dict], conversation_id: str | None = None, para: str = "") -> dict:
    """Devolve {"assunto", "corpo"}. Levanta FaltaConteudo ou ErroMotorIA.

    `historico` são as mensagens anteriores da conversa ({"role", "content"}).
    """
    pronto = _texto_pronto(texto, historico, conversation_id)
    if pronto:
        return {"assunto": pronto.get("assunto") or _assunto_para(pronto["corpo"]), "corpo": pronto["corpo"]}

    anteriores = [m["content"] for m in historico if m["role"] == "usuario"]
    pedido = "\n".join([*anteriores[-3:], texto]) if _precisa_das_anteriores(texto) else texto
    if not _tem_o_que_dizer(pedido) and not _RE_SOBRE_O_ZANE.search(_normal(pedido)):
        raise FaltaConteudo("email_sobre_o_que")

    zane = config.get_setting("nome", "Zane")
    usuario = (config.get_setting("nome_usuario", "") or "").strip()
    sem_vocativo = _RE_VOCATIVO.sub("", re.sub(rf"^{re.escape(busca_evento.normal(zane))} ", "", _normal(texto)))
    if _RE_SOBRE_O_ZANE.search(sem_vocativo):
        system = i18n.t("redator_system_zane", zane=zane, usuario=usuario or i18n.t("redator_meu_usuario"))
        assinatura = zane
        dono = usuario or i18n.t("redator_meu_usuario")
        ao_dono = bool(para) and para.lower() == os.environ.get("GMAIL_ENDERECO", "").strip().lower()
        system += " " + i18n.t("redator_para_o_usuario" if ao_dono else "redator_para_outra_pessoa", usuario=dono)
        exemplos = _exemplos(("zane_dono",) if ao_dono else ("zane_outro",), zane=zane, usuario=dono)
    else:
        system = i18n.t("redator_system") + " " + (
            i18n.t("redator_nome_usuario", usuario=usuario) if usuario else i18n.t("redator_sem_nome"))
        exemplos, assinatura = _exemplos(("1", "2")), usuario

    for tentativa, opcoes in enumerate((OPCOES, OPCOES_DE_NOVO)):
        rascunho = motor_ia.adaptador_para_emails().perguntar_json(pedido, system, ESQUEMA, opcoes, exemplos)
        email = {"assunto": str(rascunho.get("assunto") or ""),
                 "corpo": _assinar(str(rascunho.get("corpo") or ""), assinatura)}
        lacuna = ferramentas.lacuna_em(email["assunto"] + "\n" + email["corpo"])
        if not lacuna:
            break
        if tentativa == 0:
            system += " " + i18n.t("redator_sem_lacunas", lacuna=lacuna)
    return email  # com lacuna ainda: a pessoa vê o rascunho, e o envio fica bloqueado até ela editar
