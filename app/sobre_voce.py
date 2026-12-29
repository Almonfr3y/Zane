"""
O que a pessoa pediu para o Zane guardar sobre ela ("guarda que eu sou alérgico
a dipirona"). Só entra o que ela pede; nada é deduzido da conversa.

Fica no banco local, separado da memória vetorial: dá para ver tudo, apagar item
por item, e funciona sem o modelo de embeddings. O texto vai para o modelo local
junto da pergunta e nunca para o Claude (ver contexto()).
"""
import re
import unicodedata

from app.database import get_connection
from app.i18n import t
from app.relogio import agora_utc

MAX_TEXTO = 200
MAX_FATOS = 60          # guardados
MAX_NO_CONTEXTO = 25    # enviados ao modelo: mais que isso atrasa a resposta

_INICIO = r"^(?:(?:ei|oi|ok)[ ,]+)?(?:zane[ ,:]+)?(?:por favor[ ,]+)?"
_RECHEIO = r"(?:\s+(?:aí|ai|isso|isto|pra mim|para mim|na (?:sua )?memória|na (?:sua )?memoria))*"
_GUARDAR = re.compile(
    _INICIO + r"(?:pode\s+)?(?:guarda|guarde|guardar|grava|grave|memoriza|memorize|lembra|lembre(?:-se)?|anota|anote|registra|registre"
    r"|saiba|fica sabendo|fique sabendo|n[ãa]o (?:se )?esque[cç]a|n[ãa]o esquece"
    r"|(?:eu )?quero que voc[êe] (?:saiba|guarde|lembre|se lembre))"
    + _RECHEIO + r"(?:\s*:\s*|\s+(?:de\s+)?que\s+)(?P<fato>.+)$", re.I | re.S)
_LISTAR = re.compile(
    _INICIO + r"(?:(?:me )?(?:mostra|mostre|lista|liste|conta|conte|diz|diga|fala|fale)(?: (?:pra|para) mim)? )?"
    r"(?:tudo )?(?:o )?(?:que|quais coisas|quais fatos|as coisas que) (?:é que )?(?:voc[êe]|vc|tu) (?:j[áa] )?"
    r"(?:sabe|se lembra|lembra|guardou|guarda|tem guardado|tem anotado|anotou)"
    r" (?:sobre mim|de mim|a meu respeito|a respeito de mim)\s*[?.!]*$", re.I)
_ESQUECER = re.compile(
    _INICIO + r"(?:pode\s+)?(?:esquece|esque[cç]a|esquecer|apaga|apague|tira|tire|remove|remova)"
    r"(?:\s+(?:da|de sua|da sua) mem[óo]ria)?\s+(?:que\s+|(?:tudo\s+)?o que (?:eu |voc[êe] |vc )?"
    r"(?:(?:te )?(?:falei|disse|contei|pedi)|sabe|guardou|lembra) (?:sobre|de|do|da)\s+)(?P<alvo>.+)$", re.I | re.S)
_TUDO = re.compile(r"^(?:mim|mim tudo|tudo)$", re.I)
_ESQUECER_TUDO = re.compile(_INICIO + r"(?P<sim>sim[ ,]+)?(?:pode\s+)?(?:esquece|esque[cç]a|apaga|apague) tudo"
                            r"(?: (?:o )?que (?:voc[êe]|vc) (?:sabe|guardou))? (?:sobre|de) mim\s*[.!]*$", re.I)

# Vale só por um tempo: é agenda ou lembrete, não um fato sobre a pessoa.
_PASSAGEIRO = re.compile(
    r"\b(?:hoje|ontem|anteontem|amanh[ãa]|agora|daqui a|semana que vem|m[êe]s que vem|[àa]s \d{1,2}(?:h|:|\b)"
    r"|n?(?:a|esta|essa) (?:segunda|ter[cç]a|quarta|quinta|sexta)|n?(?:o|este|esse) (?:s[áa]bado|domingo))", re.I)
_NAO_E_FATO = re.compile(r"^(?:voc[êe]|vc|tu|a gente (?:conversou|falou)|dia [ée]|horas?\b|precis[oa]|tenho que|temos que)\b", re.I)
_SEGREDO = re.compile(r"\b(?:senhas?|pin|cvv|token|c[óo]digo de seguran[cç]a|n[úu]mero do (?:meu )?cart[ãa]o)\b", re.I)

# "meu telefone é 1" depois de "meu telefone é 2" corrige; "meu irmão é médico" e "meu irmão é alto" somam.
_UNICO = re.compile(
    r"^(?P<chave>(?:(?:o|a) )?(?:(?:nome|anivers[áa]rio|telefone|celular|endere[cç]o|idade|placa|cpf) d[eoa]s? .+?"
    r"|(?:meu|minha) (?:nome|anivers[áa]rio|telefone|celular|endere[cç]o|idade|placa|cpf|cep|cidade|comida favorita|cor favorita|time))"
    r"(?= (?:é|e|eh|fica|agora é) )|.+?(?= se chama ))", re.I)

_VAZIAS = set("a o as os um uma de do da dos das e em no na nos nas que eu me meu minha meus minhas sou é eh esta estou "
              "tenho ter tem com por para pra se nao ja foi ser mais muito sobre isso".split())


def _simples(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", texto)).strip()


def _palavras(texto: str) -> set[str]:
    return {p[:6] for p in _simples(texto).split() if p not in _VAZIAS and len(p) > 1}


def ler(texto: str) -> tuple[str, str] | None:
    """("guardar", fato), ("listar", ""), ("esquecer", alvo) ou ("esquecer_tudo", "sim"|""). None = outro assunto."""
    texto = texto.strip()
    if _LISTAR.match(texto):
        return "listar", ""
    if m := _ESQUECER_TUDO.match(texto):
        return "esquecer_tudo", "sim" if m["sim"] else ""
    if texto.endswith("?"):
        return None
    if m := _ESQUECER.match(texto):
        alvo = m["alvo"].strip(" .!")
        return ("esquecer_tudo", "") if _TUDO.match(alvo) else ("esquecer", alvo)
    if m := _GUARDAR.match(texto):
        fato = re.sub(r"\s+", " ", m["fato"]).strip(" .!")
        if len(fato) > 3 and not _PASSAGEIRO.search(fato) and not _NAO_E_FATO.match(fato):
            return "guardar", fato
    return None


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sobre_voce (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                texto TEXT NOT NULL,
                criado_em TEXT NOT NULL         -- UTC
            )
        """)
        conn.commit()


def todos() -> list[dict]:
    init_table()
    with get_connection() as conn:
        return [dict(r) for r in conn.execute("SELECT id, texto, criado_em FROM sobre_voce ORDER BY id")]


def _chave(fato: str) -> str | None:
    m = _UNICO.match(fato)
    return re.sub(r"^(?:o|a) ", "", _simples(m["chave"])) if m else None


def guardar(fato: str) -> dict:
    """Devolve {"situacao": guardado|ja_tinha|trocado|segredo|longo|cheio, "texto", "antes"}."""
    fato = re.sub(r"\s+", " ", fato).strip(" .!")
    if _SEGREDO.search(fato):
        return {"situacao": "segredo", "texto": fato}
    if not fato or len(fato) > MAX_TEXTO:
        return {"situacao": "longo", "texto": fato}
    atuais = todos()
    if any(_simples(f["texto"]) == _simples(fato) for f in atuais):
        return {"situacao": "ja_tinha", "texto": fato}
    chave = _chave(fato)
    antigo = next((f for f in atuais if chave and _chave(f["texto"]) == chave), None)
    if not antigo and len(atuais) >= MAX_FATOS:
        return {"situacao": "cheio", "texto": fato}
    with get_connection() as conn:
        if antigo:
            conn.execute("UPDATE sobre_voce SET texto = ?, criado_em = ? WHERE id = ?",
                         (fato, agora_utc().isoformat(), antigo["id"]))
        else:
            conn.execute("INSERT INTO sobre_voce (texto, criado_em) VALUES (?, ?)", (fato, agora_utc().isoformat()))
        conn.commit()
    return {"situacao": "trocado" if antigo else "guardado", "texto": fato, "antes": antigo["texto"] if antigo else None}


def apagar(fato_id: int) -> bool:
    init_table()
    with get_connection() as conn:
        apagados = conn.execute("DELETE FROM sobre_voce WHERE id = ?", (fato_id,)).rowcount
        conn.commit()
    return apagados > 0


def apagar_todos() -> int:
    init_table()
    with get_connection() as conn:
        apagados = conn.execute("DELETE FROM sobre_voce").rowcount
        conn.commit()
    return apagados


def procurar(alvo: str) -> list[dict]:
    """Os fatos de que a pessoa está falando: o texto igual, ou todos que têm as palavras dela."""
    fatos = todos()
    iguais = [f for f in fatos if _simples(f["texto"]) == _simples(alvo)]
    palavras = _palavras(alvo)
    return iguais or [f for f in fatos if palavras and palavras <= _palavras(f["texto"])]


def _lista(fatos: list[dict]) -> str:
    return "\n".join(f"• {f['texto']}" for f in fatos)


def responder(texto: str) -> str | None:
    """A resposta ao pedido, já feito. None = outro assunto."""
    pedido = ler(texto)
    if pedido is None:
        return None
    acao, conteudo = pedido
    if acao == "guardar":
        r = guardar(conteudo)
        return t(f"sobre_{r['situacao']}", fato=r["texto"], antes=r.get("antes"), limite=MAX_TEXTO)
    if acao == "listar":
        fatos = todos()
        return t("sobre_lista", fatos=_lista(fatos)) if fatos else t("sobre_nada")
    if acao == "esquecer_tudo":
        if conteudo != "sim":
            quantos = len(todos())
            return t("sobre_confirmar_tudo", quantos=quantos) if quantos else t("sobre_nada")
        apagar_todos()
        return t("sobre_esqueci_tudo")
    achados = procurar(conteudo)
    if len(achados) == 1:
        apagar(achados[0]["id"])
        return t("sobre_esqueci", fato=achados[0]["texto"])
    if achados:
        return t("sobre_varios", fatos=_lista(achados))
    return t("sobre_nao_achei")


def contexto(motor_local: bool) -> str:
    """Bloco para o modelo, ou "". Com o motor externo (Claude) nada sai daqui."""
    if not motor_local:
        return ""
    fatos = todos()[-MAX_NO_CONTEXTO:]
    linhas = "\n".join(t("sobre_contexto_fato", fato=f["texto"]) for f in fatos)
    return f"{t('sobre_contexto_label')}:\n{linhas}" if fatos else ""


def pergunta_pessoal(texto: str) -> bool:
    """A pergunta é sobre a própria pessoa e há fatos guardados: resposta antiga do cache pode estar vencida."""
    return bool(re.search(r"\b(?:eu|me|mim|meus?|minhas?|comigo)\b", texto, re.I)) and bool(todos())
