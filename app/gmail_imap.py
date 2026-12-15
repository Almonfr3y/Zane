"""
Leitura (somente leitura) da aba Principal do Gmail por IMAP.

Usa só a biblioteca padrão. A caixa é aberta com select(readonly=True) e as
mensagens são lidas com BODY.PEEK[], então nada é marcado como lido nem
alterado. As credenciais (GMAIL_ENDERECO e GMAIL_SENHA_APP) vêm do ambiente
a cada chamada; a senha nunca é registrada em log.
"""
import email
import imaplib
import os
import re
import socket
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

HOST = "imap.gmail.com"
PORTA = 993
TAMANHO_CORPO = 2000
TIMEOUT = 30


class ErroGmail(Exception):
    """Falha genérica ao falar com o Gmail."""


class CredenciaisInvalidas(ErroGmail):
    """O Gmail recusou o endereço ou a senha de app."""


class ImapDesligado(ErroGmail):
    """O acesso por IMAP está desativado na conta."""


class SemConexao(ErroGmail):
    """Não foi possível alcançar o servidor do Gmail."""


def configurado() -> bool:
    return bool(os.environ.get("GMAIL_ENDERECO")) and bool(os.environ.get("GMAIL_SENHA_APP"))


def _traduzir(erro: Exception) -> ErroGmail:
    """Converte exceções do imaplib/socket nas exceções do módulo."""
    if isinstance(erro, ErroGmail):
        return erro
    if isinstance(erro, OSError):  # inclui socket.gaierror, timeout e erros de SSL
        return SemConexao("sem conexão com o Gmail")
    texto = str(erro).lower()
    if "imap" in texto and ("disabled" in texto or "not enabled" in texto or "desativ" in texto):
        return ImapDesligado("IMAP desativado")
    if "authenticationfailed" in texto or "invalid credentials" in texto:
        return CredenciaisInvalidas("credenciais recusadas")
    return ErroGmail("falha na leitura do Gmail")


def _abrir():
    """Conecta e autentica; devolve a conexão IMAP."""
    try:
        conexao = imaplib.IMAP4_SSL(HOST, PORTA, timeout=TIMEOUT)
    except (OSError, imaplib.IMAP4.error) as e:
        raise _traduzir(e) from None
    try:
        conexao.login(os.environ.get("GMAIL_ENDERECO", ""), os.environ.get("GMAIL_SENHA_APP", ""))
    except (OSError, imaplib.IMAP4.error) as e:
        _fechar(conexao)
        raise _traduzir(e) from None
    return conexao


def _fechar(conexao) -> None:
    try:
        conexao.logout()
    except Exception:
        pass


def testar_conexao() -> None:
    """Faz login e logout. Levanta CredenciaisInvalidas, ImapDesligado ou SemConexao."""
    conexao = _abrir()
    _fechar(conexao)


class _HtmlParaTexto(HTMLParser):
    _BLOCOS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._ignorar = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._ignorar += 1
        elif tag in self._BLOCOS:
            self.partes.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._ignorar = max(0, self._ignorar - 1)
        elif tag in self._BLOCOS:
            self.partes.append("\n")

    def handle_data(self, dados):
        if not self._ignorar:
            self.partes.append(dados)


def _html_para_texto(html: str) -> str:
    parser = _HtmlParaTexto()
    parser.feed(html)
    parser.close()
    linhas = (re.sub(r"[ \t\r\f\v]+", " ", l).strip() for l in "".join(parser.partes).split("\n"))
    return "\n".join(l for l in linhas if l)


def _cabecalho(msg, nome: str) -> str:
    valor = msg.get(nome)
    if not valor:
        return ""
    try:
        return str(make_header(decode_header(str(valor)))).strip()
    except Exception:
        return str(valor).strip()


def _texto_da_parte(parte) -> str:
    carga = parte.get_payload(decode=True)
    if carga is None:
        return ""
    charset = parte.get_content_charset() or "utf-8"
    try:
        return carga.decode(charset, errors="replace")
    except LookupError:
        return carga.decode("utf-8", errors="replace")


def _corpo(msg) -> str:
    plano = html = None
    for parte in msg.walk():
        if parte.is_multipart() or parte.get_content_disposition() == "attachment":
            continue
        tipo = parte.get_content_type()
        if tipo == "text/plain" and plano is None:
            plano = _texto_da_parte(parte)
        elif tipo == "text/html" and html is None:
            html = _texto_da_parte(parte)
    if plano is not None and plano.strip():
        texto = plano.strip()
    elif html is not None:
        texto = _html_para_texto(html)
    else:
        texto = ""
    return texto[:TAMANHO_CORPO]


def _data_iso(msg) -> str:
    bruto = msg.get("Date")
    if not bruto:
        return ""
    try:
        return parsedate_to_datetime(str(bruto)).isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def _interpretar(uid: int, bruto: bytes) -> dict:
    msg = email.message_from_bytes(bruto)
    return {
        "uid": uid,
        "remetente": _cabecalho(msg, "From"),
        "assunto": _cabecalho(msg, "Subject"),
        "data": _data_iso(msg),
        "corpo": _corpo(msg),
    }


def _mensagens_do_fetch(dados) -> list:
    """Extrai (uid, bytes) da resposta do UID FETCH no formato do imaplib.

    A resposta é uma lista de tuplas (b'1 (UID 41 BODY[] {n}', bytes) seguidas de
    b')'; o UID pode também vir no trecho final, como b' UID 41)'.
    """
    achados = []
    pendente = None  # [uid, bruto]
    for item in dados:
        if isinstance(item, tuple):
            if pendente and pendente[0] is not None:
                achados.append(tuple(pendente))
            m = re.search(rb"UID (\d+)", item[0])
            pendente = [int(m.group(1)) if m else None, item[1]]
        elif isinstance(item, (bytes, bytearray)) and pendente is not None and pendente[0] is None:
            m = re.search(rb"UID (\d+)", item)
            if m:
                pendente[0] = int(m.group(1))
    if pendente and pendente[0] is not None:
        achados.append(tuple(pendente))
    return achados


def buscar_novos(desde_uid, uidvalidity, limite: int) -> dict:
    """Lê os e-mails novos da aba Principal.

    Sem desde_uid (ou com UIDVALIDITY diferente) busca as últimas 24 h; senão,
    tudo depois de desde_uid. Devolve os `limite` mais recentes, do mais novo ao
    mais antigo; `fora` conta os que ficaram de fora pelo limite e `ultimo_uid`
    é o maior UID encontrado (None se não havia nada novo).
    """
    conexao = _abrir()
    try:
        tipo, _ = conexao.select("INBOX", readonly=True)
        if tipo != "OK":
            raise ErroGmail("não foi possível abrir a caixa de entrada")
        _, valores = conexao.response("UIDVALIDITY")
        try:
            validade = int(valores[0])
        except (TypeError, ValueError, IndexError):
            raise ErroGmail("UIDVALIDITY ausente") from None

        if desde_uid is None or uidvalidity != validade:
            criterio = ("X-GM-RAW", '"category:primary newer_than:1d"')
            desde_uid = None
        else:
            criterio = ("UID", f"{desde_uid + 1}:*", "X-GM-RAW", '"category:primary"')
        tipo, dados = conexao.uid("SEARCH", *criterio)
        if tipo != "OK":
            raise ErroGmail("busca recusada pelo Gmail")
        uids = sorted({int(u) for u in (dados[0] or b"").split()})
        if desde_uid is not None:
            uids = [u for u in uids if u > desde_uid]  # o IMAP devolve o último UID se não há mais novo

        escolhidos = uids[-limite:] if limite > 0 else []
        fora = len(uids) - len(escolhidos)
        emails = []
        if escolhidos:
            tipo, dados = conexao.uid("FETCH", ",".join(str(u) for u in escolhidos), "(BODY.PEEK[])")
            if tipo != "OK":
                raise ErroGmail("leitura recusada pelo Gmail")
            emails = [_interpretar(u, b) for u, b in _mensagens_do_fetch(dados)]
            emails.sort(key=lambda e: e["uid"], reverse=True)
        return {
            "emails": emails,
            "fora": fora,
            "ultimo_uid": uids[-1] if uids else None,
            "uidvalidity": validade,
        }
    except (OSError, imaplib.IMAP4.error) as e:
        raise _traduzir(e) from None
    finally:
        _fechar(conexao)
