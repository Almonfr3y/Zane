"""
Travas das ações do PC. Módulo puro: só lê texto.

O modelo escolhe a ferramenta e copia os nomes, mas quem manda é a mensagem da
pessoa: o nome precisa estar nela, e pergunta não vira ação. Assim nem um erro do
modelo nem um texto de fora (Wikipédia, nome de arquivo) mexe no computador.
"""
import re
import unicodedata

NOMES = frozenset({"abrir_app", "abrir_pasta", "buscar_arquivo", "criar_pasta", "mover_arquivo", "instalar_app"})

# Pastas pessoais têm vários nomes: cada grupo vira uma palavra só antes de comparar.
_SINONIMOS = (
    ("imagens", r"imagens|imagem|fotos?|fotografias|pictures|photos?"),
    ("musicas", r"musicas?|music"),
    ("videos", r"videos?"),
    ("downloads", r"downloads?|transferencias|baixados"),
    ("documentos", r"documentos|documents"),
    ("areadetrabalho", r"area de trabalho|desktop"),
)
_SINONIMOS = [(nome, re.compile(rf"\b(?:{forma})\b")) for nome, forma in _SINONIMOS]

# Palavras que o modelo acrescenta ou tira sem mudar o nome.
LIGACAO = frozenset("o a os as um uma de do da dos das em no na nos nas e para pra the of my in to meu minha meus minhas "
                     "pasta arquivo app aplicativo programa folder file".split())
_RE_EXTENSAO = re.compile(r"\.[A-Za-z0-9]{1,5}\s*$")

_ANTES = (r"^(?:(?:zane|oi|ola|ei|por favor|please|pode|poderia|consegue|voce|quero|queria|preciso|can you|could you|"
          r"hey|agora|me|que) )*")
_RE_PERGUNTA = re.compile(
    _ANTES + r"(?:(?:sabe(?: me)?(?: dizer)?|saber|diz|diga|explica|explique|ensina|tell me|explain) )*"
    r"(?:como|o que (?:e|sao|significa|faz)|por ?que|para que serve|pra que serve|"
    r"qual (?:e )?a (?:diferenca|vantagem)|how|what (?:is|are|s)|why)\b")
_RE_PEDIDO = re.compile(
    _ANTES + r"(?:abr(?:a|e|ir)|ach(?:a|e|ar)|procur(?:a|e|ar)|busc(?:a|ar)|busque|encontr(?:a|e|ar)|"
    r"mov(?:a|e|er)|jog(?:a|ar|ue)|coloc(?:a|ar)|coloque|guard(?:a|e|ar)|pass(?:a|e|ar)|mostr(?:a|e|ar)|"
    r"bot(?:a|e|ar)|poe|ponha|lev(?:a|e|ar)|transf(?:ere|ira|erir)|arrast(?:a|e|ar)|localiz(?:a|e|ar)|cade|"
    r"instal(?:a|e|ar)|baix(?:a|e|ar)|onde (?:esta|foi parar|ficou)|"
    r"(?:cri(?:a|e|ar)|faz|faca|fazer) (?:(?:a|uma|nova) )*pasta|"
    r"open|find|search|move|install|download|show|where is|(?:create|make) (?:(?:a|the|new) )*folder)\b")
_RE_PROCURA = re.compile(
    _ANTES + r"(?:ach(?:a|e|ar)|procur(?:a|e|ar)|busc(?:a|ar)|busque|encontr(?:a|e|ar)|localiz(?:a|e|ar)|"
    r"onde|cade|em que (?:lugar|pasta)|tem alg\w+|find|search|look for|where)\b")
_RE_LEVAR = re.compile(
    r"\b(?:mov(?:a|e|er)|jog(?:a|ar|ue)|coloc(?:a|ar)|coloque|bot(?:a|e|ar)|poe|ponha|guard(?:a|e|ar)|pass(?:a|e|ar)|"
    r"lev(?:a|e|ar)|mand(?:a|e|ar)|transf(?:ere|ira|erir)|arrast(?:a|e|ar)|tir(?:a|e|ar)|move|put|send|transfer|drag)\b")
_OUTRA_ACAO = (r"(?:copi(?:a|e|ar)|duplic(?:a|ar)|duplique|renome(?:ia|ie|ar)|apag(?:a|ar|ue)|delet(?:a|e|ar)|"
               r"exclu(?:i|a|ir)|copy|duplicate|rename|delete|remove)\b")
_RE_OUTRA_ACAO = re.compile(rf"{_ANTES}{_OUTRA_ACAO}|\b(?:e|and) {_OUTRA_ACAO}")
_RE_CRIAR_PASTA = re.compile(
    r"\b(?:cria|crie|criar|criando|faz|faca|fazer|create|make) (?:\w+ ){0,3}(?:pasta|folder)\b|"
    r"\b(?:quero|queria|preciso de) uma (?:nova )?pasta\b|"
    r"\b(?:pasta nova|nova pasta|new folder)\b")

_ORDINAIS = {p: n for n, formas in enumerate(
    ("primeir[oa] first", "segund[oa] second", "terceir[oa] third", "quart[oa] fourth", "quint[oa] fifth"), 1)
    for p in formas.split()}
_RE_NUMERO = re.compile(r"(?:(?:o|a|os|as|the|numero|number|item|opcao|option) )*(\w+?)[oa]?(?: (?:opcao|item|one|option))?")


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento nem pontuação, espaços simples."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", sem_acento).split())


def e_pergunta(texto: str) -> bool:
    """A pessoa quer uma explicação, não uma ação ("como instalar o gimp?")."""
    return bool(_RE_PERGUNTA.match(normalizar(texto)))


def parece_pedido(texto: str) -> bool:
    """Pedido de ação no PC: não pode ser respondido pelo cache nem por uma lembrança."""
    normal = normalizar(texto)
    return bool(_RE_PEDIDO.match(normal)) and not _RE_PERGUNTA.match(normal)


def pediu_criar_pasta(texto: str) -> bool:
    return bool(_RE_CRIAR_PASTA.search(normalizar(texto)))


def so_procura(texto: str) -> bool:
    """"Acha o boleto em Documentos": quer achar, não mover."""
    normal = normalizar(texto)
    return bool(_RE_PROCURA.match(normal)) and not _RE_LEVAR.search(normal)


def pede_outra_acao(texto: str) -> bool:
    """Copiar, renomear ou apagar: o Zane não faz, e mover no lugar seria um erro."""
    return bool(_RE_OUTRA_ACAO.search(normalizar(texto)))


def resolver(nome: str, argumentos: dict, texto: str) -> tuple[str, dict]:
    """O modelo só conhece buscar_arquivo; com `mover_para` preenchido, a ação é mover_arquivo."""
    if nome != "buscar_arquivo" or not isinstance(argumentos, dict):
        return nome, argumentos
    destino = argumentos.get("mover_para")
    if not isinstance(destino, str) or not destino.strip() or so_procura(texto):
        return nome, argumentos
    return "mover_arquivo", {"arquivo": argumentos.get("termos"), "destino": destino}


def palavras(texto: str) -> list[str]:
    normal = normalizar(texto)
    for nome, forma in _SINONIMOS:
        normal = forma.sub(nome, normal)
    return normal.split()


def veio_da_pessoa(valor: str, texto: str) -> bool:
    """O nome que o modelo mandou está escrito na mensagem da pessoa?"""
    if not isinstance(valor, str):
        return False
    pedidas = [p for p in palavras(_RE_EXTENSAO.sub("", valor)) if p not in LIGACAO]
    if not pedidas:
        return False
    ditas = palavras(texto)
    if set(pedidas) <= set(ditas):
        return True
    # "vscode" e "vs code": compara colado, mas só com palavras inteiras.
    colado = "".join(pedidas)
    return any("".join(ditas[i:j]) == colado for i in range(len(ditas)) for j in range(i + 1, min(i + 4, len(ditas)) + 1))


def numero(valor: str) -> int | None:
    """Item de uma lista numerada: "o 1", "2", "o segundo"."""
    if not isinstance(valor, str):
        return None
    normal = normalizar(valor)
    achado = _RE_NUMERO.fullmatch(normal)
    if not achado:
        return None
    if achado[1].isdigit():
        return int(achado[1]) or None if len(achado[1]) <= 2 else None
    for palavra in normal.split():
        for forma, n in _ORDINAIS.items():
            if re.fullmatch(forma, palavra):
                return n
    return None
