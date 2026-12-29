"""
Busca na Wikipédia offline: um arquivo ZIM do Kiwix lido com o libzim.

Usa o índice de texto completo que já vem no arquivo (sem indexação nossa);
se o arquivo não tiver, cai para a busca por título. Qualquer falha do
arquivo (sumiu, incompleto, corrompido) vira "nada achado": o Zane responde
como sem fonte, nunca quebra.

Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md
"""
import html
import logging
import re
import threading
from html.parser import HTMLParser

logger = logging.getLogger(__name__)

PREFIXO_URL = "/fonte/artigo/"
TAMANHO_INTRO = 5000  # quem escolhe as frases que vão ao modelo é o fonte_trecho
MAX_FICHA = 40
MAX_VALOR_FICHA = 150

_abertos: dict[str, object] = {}
_lock = threading.Lock()


def _abrir(arquivo: str):
    """Archive em cache por caminho (abrir a cada pergunta é lento). None se não abrir."""
    with _lock:
        if arquivo in _abertos:
            return _abertos[arquivo]
        try:
            from libzim.reader import Archive
            archive = Archive(arquivo)
        except Exception as e:
            logger.warning(f"Não foi possível abrir o arquivo da Wikipédia {arquivo!r}: {e}")
            return None
        _abertos[arquivo] = archive
        return archive


def fechar(arquivo: str | None = None) -> None:
    """Esquece o arquivo aberto (antes de apagar ou trocar)."""
    with _lock:
        if arquivo is None:
            _abertos.clear()
        else:
            _abertos.pop(arquivo, None)


class _Introducao(HTMLParser):
    """Junta os parágrafos do começo do artigo, até o primeiro subtítulo."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragrafos: list[str] = []
        self._atual: list[str] | None = None
        self._ignorar = 0
        self.fim = False

    def handle_starttag(self, tag, attrs):
        if self.fim:
            return
        if tag in ("h2", "h3") and self.paragrafos:
            self.fim = True
        elif tag == "p":
            self._atual = []
        elif tag in ("sup", "style", "script", "table") or (tag == "span" and ("class", "noprint") in attrs):
            self._ignorar += 1

    def handle_endtag(self, tag):
        if tag in ("sup", "style", "script", "table") and self._ignorar:
            self._ignorar -= 1
        elif tag == "p" and self._atual is not None:
            texto = " ".join("".join(self._atual).split())
            if len(texto) > 20:
                self.paragrafos.append(texto)
            self._atual = None

    def handle_data(self, data):
        if self._atual is not None and not self._ignorar and not self.fim:
            self._atual.append(data)


class _Ficha(HTMLParser):
    """Linhas "rótulo: valor" da ficha técnica (infobox), a tabela no alto do artigo."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas: list[tuple[str, str]] = []
        self._profundidade = 0  # tabelas abertas a partir da ficha
        self._celulas: list[list[str]] = []
        self._ignorar = 0
        self._secao = ""  # "População", a linha antes de "• Total"
        self.fim = False

    def handle_starttag(self, tag, attrs):
        if self.fim:
            return
        if tag == "table":
            if self._profundidade or "infobox" in (dict(attrs).get("class") or ""):
                self._profundidade += 1
        elif not self._profundidade:
            return
        elif tag in ("sup", "style", "script"):
            self._ignorar += 1
        elif self._profundidade > 1:
            return
        elif tag == "tr":
            self._celulas = []
        elif tag in ("td", "th"):
            self._celulas.append([])
        elif tag in ("br", "li", "div", "p") and self._celulas:
            self._celulas[-1].append(" ")

    def handle_endtag(self, tag):
        if self.fim or not self._profundidade:
            return
        if tag == "table":
            self._profundidade -= 1
            self.fim = self._profundidade == 0
        elif tag in ("sup", "style", "script") and self._ignorar:
            self._ignorar -= 1
        elif tag == "tr" and self._profundidade == 1 and self._celulas:
            rotulo, valor = (" ".join("".join(c).split()) for c in (self._celulas + [[]])[:2])
            if rotulo.startswith("•"):
                rotulo = f"{self._secao} {rotulo.strip('• ')}".strip()
            elif rotulo and not valor:
                self._secao = rotulo.strip(" :")[:30]
            if len(self._celulas) == 2 and rotulo and valor and len(rotulo) <= 40 and len(self.linhas) < MAX_FICHA:
                self.linhas.append((rotulo.strip(" :"), valor[:MAX_VALOR_FICHA]))
            self._celulas = []

    def handle_data(self, data):
        if self._profundidade == 1 and self._celulas and not self._ignorar and not self.fim:
            self._celulas[-1].append(data)


def _ficha(conteudo: bytes) -> list[tuple[str, str]]:
    leitor = _Ficha()
    leitor.feed(conteudo.decode("utf-8", errors="replace"))
    return leitor.linhas


# Pronúncia e nome em outras línguas, entre parênteses: ocupam o lugar da resposta.
_PARENTESES = re.compile(r"\s*\((?:[^()]|\([^()]*\))*\)")
_ESTRANGEIRO = re.compile(r"\bAFI\b|pronunci|romaniz|escutar|ouvir|\bem [a-zà-ú]+( [a-zà-ú]+)?:|\[[^\]]*[ˈəɐɾʁʃʒɔɛ]", re.I)
_DESAMBIGUACAO = re.compile(r"\b(pode|podem)( também)?( se)? (referir|refere|significar)", re.I)


def _limpar(texto: str) -> str:
    texto = re.sub(r"\[\d+\]|\[nota \d+\]", "", html.unescape(texto))
    texto = _PARENTESES.sub(lambda m: "" if _ESTRANGEIRO.search(m.group()) else m.group(), texto)
    return " ".join(texto.split())


def _introducao(conteudo: bytes) -> str:
    leitor = _Introducao()
    leitor.feed(conteudo.decode("utf-8", errors="replace"))
    texto = _limpar(" ".join(leitor.paragrafos))
    if len(texto) > TAMANHO_INTRO:
        texto = texto[:TAMANHO_INTRO].rsplit(" ", 1)[0] + "…"
    return texto


def _por_titulo(archive, termos: str, n: int) -> list[str]:
    """Artigos cujo título é exatamente um trecho seguido das palavras de busca ("Segunda
    Guerra Mundial", "Austrália"). Os com maiúscula vêm antes, e os mais longos primeiro:
    a busca por texto completo não dá preferência ao artigo do assunto."""
    palavras = termos.split()
    trechos = [palavras[i:j] for i in range(len(palavras)) for j in range(i + 1, len(palavras) + 1)]
    trechos.sort(key=lambda t: (not any(p[:1].isupper() for p in t), -len(t)))
    achados = []
    for trecho in trechos:
        frase = " ".join(trecho)
        caminho = (frase[:1].upper() + frase[1:]).replace(" ", "_")
        if caminho not in achados and archive.has_entry_by_path(caminho):
            achados.append(caminho)
            if len(achados) >= n:
                break
    return achados


def _caminhos(archive, termos: str, n: int) -> list[str]:
    """A busca do ZIM exige todas as palavras. Sem resultado, tira a primeira e tenta de novo:
    em pergunta o verbo costuma vir antes do assunto ("escreveu Dom Casmurro")."""
    palavras = termos.split()
    while palavras:
        caminhos = _buscar_uma_vez(archive, " ".join(palavras), n)
        if caminhos:
            return caminhos
        palavras = palavras[1:]
    return []


def _buscar_uma_vez(archive, termos: str, n: int) -> list[str]:
    if archive.has_fulltext_index:
        from libzim.search import Query, Searcher
        busca = Searcher(archive).search(Query().set_query(termos))
        return [r if isinstance(r, str) else r.path for r in busca.get_results(0, n)]
    from libzim.suggestion import SuggestionSearcher
    busca = SuggestionSearcher(archive).suggest(termos)
    return [r if isinstance(r, str) else r.path for r in busca.get_results(0, n)]


def _existentes(archive, titulos, n: int) -> list[str]:
    """Os primeiros `n` títulos da lista que são artigos do arquivo."""
    achados = []
    for titulo in titulos:
        caminho = titulo.replace(" ", "_")
        if archive.has_entry_by_path(caminho):
            achados.append(caminho)
            if len(achados) >= n:
                break
    return achados


def buscar(arquivo: str, termos: str, n: int = 2, assuntos=()) -> list[dict]:
    """Até n trechos {titulo, texto, ficha, do_assunto, url, tipo="offline"}; [] se nada ou se o arquivo falhar.

    `assuntos`: títulos que a pergunta sugere (fonte_trecho.assuntos), tentados
    antes da busca por palavras."""
    if not arquivo or not termos.strip():
        return []
    archive = _abrir(arquivo)
    if archive is None:
        return []
    trechos = []
    try:
        # A busca por palavras sempre tem lugar: metade das vagas, no mínimo uma.
        do_assunto = _existentes(archive, assuntos, n - max(1, n // 3))
        caminhos = list(do_assunto) or _por_titulo(archive, termos, n)
        caminhos += [c for c in _caminhos(archive, termos, n) if c not in caminhos]
        for caminho in caminhos:
            if len(trechos) >= n:
                break
            entrada = archive.get_entry_by_path(caminho)
            if entrada.is_redirect:
                entrada = entrada.get_redirect_entry()
            if any(t["titulo"] == entrada.title for t in trechos):
                continue  # redirecionamento para um artigo já pego
            conteudo = bytes(entrada.get_item().content)
            texto = _introducao(conteudo)
            if "(desambiguação)" in entrada.title or _DESAMBIGUACAO.search(texto[:120]):
                continue  # só uma lista de outros artigos
            if texto:
                trechos.append({"titulo": entrada.title, "texto": texto, "ficha": _ficha(conteudo),
                                "do_assunto": caminho in do_assunto, "nome_buscado": caminho.replace("_", " "),
                                "url": PREFIXO_URL + entrada.path, "tipo": "offline"})
    except Exception as e:
        logger.warning(f"Falha ao buscar no arquivo da Wikipédia: {e}")
        return trechos
    return trechos


def item(arquivo: str, caminho: str) -> tuple[bytes, str] | None:
    """Conteúdo e tipo (mimetype) de um item do arquivo — artigo, CSS, imagem; None se não existir."""
    archive = _abrir(arquivo) if arquivo else None
    if archive is None:
        return None
    try:
        entrada = archive.get_entry_by_path(caminho)
        if entrada.is_redirect:
            entrada = entrada.get_redirect_entry()
        conteudo = entrada.get_item()
        return bytes(conteudo.content), conteudo.mimetype
    except Exception:
        return None


def artigo_html(arquivo: str, caminho: str) -> bytes | None:
    """HTML do artigo guardado no arquivo; None se não existir."""
    achado = item(arquivo, caminho)
    return achado[0] if achado else None


def arquivo_valido(arquivo: str) -> bool:
    """True se o caminho abre como arquivo ZIM."""
    fechar(arquivo)
    return _abrir(arquivo) is not None
