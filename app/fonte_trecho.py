"""
De uma pergunta para o pedaço certo da Wikipédia.

- assuntos(): os títulos de artigo que a pergunta sugere, do mais ao menos
  provável ("Quem escreveu "Senhora"?" -> "Senhora (livro)", "Senhora"…);
- pontuar(): quanto um artigo parece responder à pergunta;
- resumir(): a linha da ficha técnica e as frases que respondem, no limite de
  tamanho (cada letra a mais custa tempo de leitura do modelo).

Tudo por regras de palavra, sem chamar o modelo e sem acessar nada.
"""
import re

from app import fonte_filtro
from app.fonte_filtro import _normalizar as normalizar

MAX_PALAVRAS_TITULO = 8

# (verbos ou palavras da pergunta, sentidos do título entre parênteses, rótulos da
#  ficha técnica, raízes que aparecem na frase que responde)
_INTENCOES = [
    (r"escreveu|autora?|escrito|escrita|romance|livro|obra|publicad[oa]", ("livro", "romance", "conto", "poema", "peça"),
     ("autor", "escritor"), ("escrit", "autor", "romance d", "livro d", "obra d", "poema d", "conto d", "peca d")),
    (r"pintou|quadro|pintura|pintad[oa]", ("quadro", "pintura"), ("autor", "artista", "pintor"),
     ("pint", "quadro d", "autor")),
    (r"compos|composta|opera|musica|sinfonia", ("ópera", "música", "canção"), ("compositor", "musica", "autor"),
     ("compos", "opera d", "musica d")),
    (r"dirigiu|filme|diretor|diretora", ("filme",), ("direcao", "diretor", "realizacao"), ("dirigid", "direcao", "filme d")),
    (r"esculpiu|escultura", ("escultura",), ("autor", "escultor"), ("escul",)),
    (r"capital", ("estado", "país"), ("capital",), ("capital",)),
    (r"moeda", (), ("moeda",), ("moeda",)),
    (r"lingua|idioma", (), ("lingua oficial", "linguas oficiais", "idioma oficial", "lingua"), ("lingua", "idioma")),
    (r"simbolo", ("elemento químico",), ("simbolo", "nome, simbolo"), ("simbolo",)),
    (r"numero atomico", ("elemento químico",), ("nome, simbolo", "numero atomico"), ("numero atomico",)),
    (r"inventou|inventor|inventora|criou|criador", (), ("inventor", "criador"), ("invent", "cria", "patente")),
    (r"descobriu|descobridor|descoberta", (), ("descobridor", "descoberto por", "descoberta"), ("descob",)),
    (r"liderou|lider", (), ("lider", "comandantes"), ("lider", "comand", "chefi")),
    (r"venceu|ganhou|vencedor", (), ("vencedor", "campeao"), ("venc", "campea")),
    (r"altura|altitude", (), ("altitude", "altura"), ("altitude", "altura", "metros")),
    (r"populacao|habitantes", (), ("populacao", "habitantes"), ("habitantes", "populacao")),
]
_QUANDO = re.compile(r"\b(quando|que ano|que seculo|que data)\b")
_ROTULOS_DATA = ("data", "lancamento", "publicacao", "inicio", "periodo", "fundacao", "inauguracao", "independencia",
                 "epoca")
_ANO = re.compile(r"\b1\d{3}\b|\b20\d{2}\b|\bseculos? [ivxl]+\b")
_CITADO = re.compile(r'"([^"]+)"|“([^”]+)”|\'([^\']{3,})\'')
_ABERTURA = re.compile(r"^(em |de |a |por |para |com )?(quem|quais|qual|que|quando|onde|quantos|quantas|quanto|como|"
                       r"o que|por ?que|explique|explica|defina|define|cite)\b", re.I)
_DEFINICAO = re.compile(r"^\W*(o que (e|sao|foi|foram)|quem (e|foi|era)|explique|explica|defina|define|onde (fica|e))\b")
_SUPERLATIVO = re.compile(r"\b(maior|menor|primeir[oa]|ultim[oa]|principal) (\w{3,})")
_NUMEROS = "um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze"
COBERTURA = 0.75  # parte das palavras da pergunta que uma frase precisa ter
_LIGACAO = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "no", "na", "nos", "nas", "ao", "para",
            "pra", "um", "uma", "com", "por", "que", "ou"}


def _intencao(pergunta: str) -> tuple[tuple, tuple, tuple]:
    """(sentidos do título, rótulos da ficha, raízes) do que a pergunta quer saber."""
    # O nome da obra não diz o que se quer saber dela ("O Livro do Desassossego").
    norm = normalizar(_CITADO.sub(" ", pergunta))
    sentidos, rotulos, raizes = (), (), ()
    for palavras, s, r, z in _INTENCOES:
        if re.search(rf"\b({palavras})\b", norm):
            sentidos, rotulos, raizes = sentidos + s, rotulos + r, raizes + z
    return sentidos, rotulos, raizes


def _formas(titulo: str) -> list[str]:
    """Jeitos de escrever o mesmo título: como veio, e com as palavras em maiúscula."""
    titulo = " ".join(titulo.split()).strip(" .,;:!?")
    if not titulo:
        return []
    palavras = titulo.split()
    como_veio = titulo[:1].upper() + titulo[1:]
    maiusculas = " ".join(p if i and p.lower() in _LIGACAO else p[:1].upper() + p[1:] for i, p in enumerate(palavras))
    so_a_primeira = titulo[:1].upper() + titulo[1:].lower()
    return list(dict.fromkeys([como_veio, maiusculas, so_a_primeira]))


def assuntos(pergunta: str) -> list[str]:
    """Títulos possíveis, do mais ao menos provável. O que está entre aspas vem antes."""
    sentidos, _, _ = _intencao(pergunta)
    citados = [next(g for g in m if g) for m in _CITADO.findall(pergunta)]
    titulos: list[str] = []

    def juntar(nome: str, com_sentido: bool) -> None:
        for forma in _formas(nome):
            if com_sentido:
                titulos.extend(f"{forma} ({s})" for s in sentidos)
        titulos.extend(_formas(nome))

    for citado in citados:
        juntar(citado, True)
    resto = _ABERTURA.sub(" ", _CITADO.sub(" | ", pergunta).strip())
    trechos = []
    for parte in re.split(r"[|,;:.!?()]", resto):
        palavras = re.findall(r"[\w-]+", parte)
        for i in range(len(palavras)):
            for j in range(i + 1, min(len(palavras), i + MAX_PALAVRAS_TITULO) + 1):
                trecho = palavras[i:j]
                # Não começa nem termina em "de"/"o", salvo artigo do próprio título ("Os Lusíadas").
                if normalizar(trecho[-1]) in fonte_filtro._VAZIAS:
                    continue
                if normalizar(trecho[0]) in fonte_filtro._VAZIAS and not (trecho[0][:1].isupper() and len(trecho) > 1):
                    continue
                trechos.append(trecho)
    trechos.sort(key=lambda t: (not any(p[:1].isupper() for p in t), -len(t)))
    for trecho in trechos:
        juntar(" ".join(trecho), any(p[:1].isupper() for p in trecho) and not citados)
    return list(dict.fromkeys(titulos))


def citado(titulo: str, pergunta: str) -> bool:
    """A pergunta traz esse título entre aspas?"""
    nome = normalizar(re.sub(r"\s*\([^)]*\)$", "", titulo))
    return any(normalizar(next(g for g in m if g)).strip(" .,;:!?") == nome for m in _CITADO.findall(pergunta))


def _raizes(texto: str) -> set[str]:
    """Começo das palavras, para "inaugurada" casar com "inauguração"."""
    return {p[:6] for p in re.findall(r"\w+", normalizar(texto))
            if (len(p) >= 4 or p.isdigit()) and p not in fonte_filtro._VAZIAS}


def _ficha(trecho: dict, pergunta: str) -> str:
    """A linha da ficha técnica que responde ("Capital: Ottawa"), ou ""."""
    _, rotulos, _ = _intencao(pergunta)
    norm = normalizar(_CITADO.sub(" ", pergunta))
    if _QUANDO.search(norm):
        rotulos = (("nascimento",) if "nasc" in norm else ("morte",) if "morr" in norm else _ROTULOS_DATA)
    ficha = trecho.get("ficha") or []
    for rotulo in rotulos:
        for nome, valor in ficha:
            if normalizar(nome).startswith(rotulo):
                if _QUANDO.search(norm) and not _ANO.search(normalizar(valor)):
                    continue
                return f"{nome}: {valor}"
    return ""


def _nota_da_frase(frase: str, posicao: int, pergunta: str, titulo: str) -> float:
    norm = normalizar(frase)
    _, _, raizes = _intencao(pergunta)
    # As palavras do título estão no artigo todo: valem pouco para escolher a frase.
    do_titulo = _raizes(titulo)
    da_pergunta = _raizes(pergunta)
    comuns = _raizes(frase) & da_pergunta
    nota = 2.0 * len(comuns - do_titulo) + 0.5 * len(comuns & do_titulo)
    nota += 1.5 * any(r in norm for r in raizes)
    pergunta_norm = normalizar(pergunta)
    if _QUANDO.search(pergunta_norm) and _ANO.search(norm):
        nota += 2
    exato = _padrao_exato(pergunta_norm)
    if exato and exato.search(norm):
        nota += 3
    if posicao == 0:
        nota += 1  # a primeira frase define o assunto
    return nota


def _frases(texto: str) -> list[str]:
    # Não corta em abreviação ("D. Pedro", "séc. XX", "a.C.").
    partes = re.split(r"(?<=[.!?])(?<!\b\w\.)(?<!\bsec\.)(?<!\bséc\.)(?<!\bSão\.)(?<!\bDr\.)(?<!\bSr\.)\s+", texto.strip())
    return [p for p in partes if p]


def _padrao_exato(norm: str) -> re.Pattern | None:
    """"o maior deserto" -> a frase precisa dizer "o maior deserto" (e não "o sétimo maior");
    "quantos lados" -> um número antes de "lados"."""
    m = _SUPERLATIVO.search(norm)
    if m:
        return re.compile(rf"\b(o|a|os|as|do|da|no|na|como) {m.group(1)[:6]}\w* {re.escape(m.group(2)[:5])}")
    m = re.search(r"\bquant[oa]s (\w{3,})", norm)
    if m:
        return re.compile(rf"\b(\d+|{_NUMEROS}) (\w+ )?{re.escape(m.group(1)[:5])}")
    return None


def responde(trecho: dict, pergunta: str) -> bool:
    """Há sinal de que o trecho responde? Um trecho que não responde é pior que nenhum:
    o modelo passa a duvidar do que sabe."""
    do_assunto = trecho.get("do_assunto", False)
    if do_assunto and _ficha(trecho, pergunta):
        return True
    norm = normalizar(_CITADO.sub(" ", pergunta))
    do_titulo = _raizes(re.sub(r"\(.*?\)", "", trecho["titulo"]))
    da_pergunta = _raizes(pergunta)
    titulo_na_pergunta = bool(do_titulo) and do_titulo <= da_pergunta
    if _DEFINICAO.search(norm) and titulo_na_pergunta and not da_pergunta - do_titulo:
        return True
    _, _, raizes = _intencao(pergunta)
    # O artigo "Capital" não diz a capital de ninguém.
    if any(normalizar(trecho["titulo"]).startswith(r) for r in raizes) and not trecho["titulo"].lower() in pergunta.lower()[-len(trecho["titulo"]) - 2:]:
        return False
    exato = _padrao_exato(norm)
    quando = bool(_QUANDO.search(norm))
    for frase in _frases(trecho["texto"]):
        frase_norm = normalizar(frase)
        if (quando and not _ANO.search(frase_norm)) or (exato and not exato.search(frase_norm)):
            continue
        # As palavras do título contam como ditas em qualquer frase do artigo.
        ditas = _raizes(frase) | (do_titulo if titulo_na_pergunta else set())
        if raizes and any(r in frase_norm for r in raizes) and titulo_na_pergunta:
            return True
        if da_pergunta and len(da_pergunta & ditas) >= COBERTURA * len(da_pergunta) and (da_pergunta - do_titulo or quando):
            return True
    return False


def pontuar(trecho: dict, pergunta: str) -> float:
    """Quanto o artigo parece responder: melhor frase, ficha técnica e título."""
    frases = _frases(trecho["texto"])
    do_assunto = trecho.get("do_assunto", False)
    nota = max((_nota_da_frase(f, i, pergunta, trecho["titulo"]) for i, f in enumerate(frases)), default=0)
    if do_assunto:
        nota += 2
        # O autor de outro livro também está numa ficha: só vale a do assunto.
        if _ficha(trecho, pergunta):
            nota += 3
    titulo = _raizes(re.sub(r"\(.*?\)", "", trecho["titulo"]))
    da_pergunta = _raizes(pergunta)
    if titulo and titulo <= da_pergunta:
        nota += 1.5 * len(titulo)
    elif titulo:
        nota -= 0.5 * len(titulo - da_pergunta)
    sentidos, _, _ = _intencao(pergunta)
    sentido = re.search(r"\(([^)]*)\)$", trecho["titulo"])
    if sentido:
        nota += 2 if sentido.group(1) in sentidos else -2 if normalizar(sentido.group(1)) not in normalizar(pergunta) else 0
    return nota


def _encurtar(texto: str, limite: int) -> str:
    return texto if len(texto) <= limite else texto[:limite - 1].rsplit(" ", 1)[0] + "…"


def resumir(trecho: dict, pergunta: str, limite: int) -> str:
    """Ficha técnica (se responder) e até 2 frases, na ordem do artigo, em até `limite` letras."""
    ficha = _encurtar(_ficha(trecho, pergunta), limite // 2) if trecho.get("do_assunto") else ""
    frases = _frases(trecho["texto"])
    notas = [_nota_da_frase(f, i, pergunta, trecho["titulo"]) for i, f in enumerate(frases)]
    if _raizes(trecho["texto"]) & _raizes(pergunta):
        melhores = [i for i in sorted(range(len(frases)), key=lambda i: -notas[i])[:2] if notas[i] > 0]
    else:
        melhores = [0, 1][:len(frases)]
    livre = limite - (len(ficha) + 1 if ficha else 0)
    if melhores and len(melhores) == 2 and sum(len(frases[i]) for i in melhores) + 1 > livre:
        # Não cabem as duas: a melhor primeiro, e a outra só com o que sobrar.
        primeira = _encurtar(frases[melhores[0]], livre)
        sobra = livre - len(primeira) - 1
        partes = {melhores[0]: primeira}
        if sobra >= 60:
            partes[melhores[1]] = _encurtar(frases[melhores[1]], sobra)
    else:
        partes = {i: _encurtar(frases[i], livre) for i in melhores}
    texto = " ".join(partes[i] for i in sorted(partes))
    return "\n".join(p for p in (ficha, texto) if p)
