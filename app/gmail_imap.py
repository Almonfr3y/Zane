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


def _anexo_ics(msg) -> str | None:
    """O calendário do convite: parte text/calendar ou anexo .ics."""
    for parte in msg.walk():
        if parte.is_multipart():
            continue
        nome = (parte.get_filename() or "").lower()
        if parte.get_content_type() in ("text/calendar", "application/ics") or nome.endswith(".ics"):
            return _texto_da_parte(parte)
    return None


def _autenticado(msg) -> bool | None:
    """O Gmail confirmou o remetente? None = ele não disse.

    Só vale o cabeçalho do próprio Gmail, que fica no topo: quem envia pode
    escrever outros iguais mais abaixo.
    """
    primeiro = " ".join(str((msg.get_all("Authentication-Results") or [""])[0]).lower().split())
    if not primeiro.startswith("mx.google.com"):
        return None
    dmarc = re.search(r"\bdmarc=(\w+)", primeiro)
    if dmarc:
        return dmarc.group(1) == "pass"
    return bool(re.search(r"\b(?:spf|dkim)=pass\b", primeiro))


def _interpretar_convite(uid: int, bruto: bytes) -> dict:
    msg = email.message_from_bytes(bruto)
    return {**_interpretar(uid, bruto), "message_id": _cabecalho(msg, "Message-ID"), "ics": _anexo_ics(msg),
            "lista": bool(msg.get("List-Unsubscribe")), "autenticado": _autenticado(msg)}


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


def _numero(conexao, nome: str) -> int:
    _, valores = conexao.response(nome)
    try:
        return int(valores[0])
    except (TypeError, ValueError, IndexError):
        raise ErroGmail(f"{nome} ausente") from None


def buscar_para_convites(desde_uid, uidvalidity, limite: int = 30) -> dict:
    """E-mails depois de `desde_uid`, do mais antigo ao mais novo, sem Promoções nem Social.

    Se houver mais que `limite`, `ultimo_uid` para no último devolvido e os outros
    vêm na próxima. Sem marcador (ou com outra UIDVALIDITY) não devolve e-mails:
    só o ponto de partida, porque valem os que chegarem dali em diante.
    """
    conexao = _abrir()
    try:
        tipo, _ = conexao.select("INBOX", readonly=True)
        if tipo != "OK":
            raise ErroGmail("não foi possível abrir a caixa de entrada")
        validade = _numero(conexao, "UIDVALIDITY")
        if desde_uid is None or uidvalidity != validade:
            return {"emails": [], "ultimo_uid": _numero(conexao, "UIDNEXT") - 1, "uidvalidity": validade}

        def buscar(filtro: str) -> list[int]:
            tipo, dados = conexao.uid("SEARCH", "UID", f"{desde_uid + 1}:*", "X-GM-RAW", f'"{filtro}"')
            if tipo != "OK":
                raise ErroGmail("busca recusada pelo Gmail")
            return sorted(u for u in {int(u) for u in (dados[0] or b"").split()} if u > desde_uid)

        uids = buscar("-category:promotions -category:social smaller:10M")[:limite]
        if not uids:
            return {"emails": [], "ultimo_uid": desde_uid, "uidvalidity": validade}
        principais = set(buscar("category:primary"))
        tipo, dados = conexao.uid("FETCH", ",".join(str(u) for u in uids), "(BODY.PEEK[])")
        if tipo != "OK":
            raise ErroGmail("leitura recusada pelo Gmail")
        emails = [{**_interpretar_convite(u, b), "principal": u in principais} for u, b in _mensagens_do_fetch(dados)]
        return {"emails": sorted(emails, key=lambda e: e["uid"]), "ultimo_uid": uids[-1], "uidvalidity": validade}
    except (OSError, imaplib.IMAP4.error) as e:
        raise _traduzir(e) from None
    finally:
        _fechar(conexao)
