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
TAMANHO_INTRO = 1000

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


def _introducao(conteudo: bytes) -> str:
    leitor = _Introducao()
    leitor.feed(conteudo.decode("utf-8", errors="replace"))
    texto = " ".join(leitor.paragrafos)
    texto = re.sub(r"\[\d+\]|\[nota \d+\]", "", html.unescape(texto))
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


def buscar(arquivo: str, termos: str, n: int = 2) -> list[dict]:
    """Até n trechos {titulo, texto, url, tipo="offline"}; [] se nada ou se o arquivo falhar."""
    if not arquivo or not termos.strip():
        return []
    archive = _abrir(arquivo)
    if archive is None:
        return []
    trechos = []
    try:
        caminhos = _por_titulo(archive, termos, n)
        caminhos += [c for c in _caminhos(archive, termos, n) if c not in caminhos]
        for caminho in caminhos[:n]:
            entrada = archive.get_entry_by_path(caminho)
            if entrada.is_redirect:
                entrada = entrada.get_redirect_entry()
            if any(t["titulo"] == entrada.title for t in trechos):
                continue  # redirecionamento para um artigo já pego
            texto = _introducao(bytes(entrada.get_item().content))
            if texto:
                trechos.append({"titulo": entrada.title, "texto": texto,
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
