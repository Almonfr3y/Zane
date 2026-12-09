"""
Testes da leitura do Gmail por IMAP (app/gmail_imap.py), com um IMAP falso.

O ImapFalso devolve os dados no mesmo formato do imaplib de verdade:
tuplas ("OK", [...]), FETCH como lista de (cabecalho, bytes) seguida de b")",
e UIDVALIDITY lido por response("UIDVALIDITY").
"""
import imaplib
import socket
from email.message import EmailMessage

import pytest

from app import gmail_imap


def montar(uid, assunto="Oi", corpo="texto", de="Ana <ana@exemplo.com>", html=None, data="Tue, 09 Dec 2026 10:00:00 -0300"):
    m = EmailMessage()
    m["From"] = de
    m["Subject"] = assunto
    if data:
        m["Date"] = data
    if corpo is not None:
        m.set_content(corpo)
    if html is not None:
        if corpo is None:
            m.set_content(html, subtype="html")
        else:
            m.add_alternative(html, subtype="html")
    return m.as_bytes()


class ImapFalso:
    """Substitui imaplib.IMAP4_SSL. Configure pela classe antes de usar."""
    mensagens = {}          # uid -> bytes RFC 822
    uidvalidity = 7
    erro_login = None
    instancias = []

    def __init__(self, host, port=993, *a, **k):
        self.host, self.port = host, port
        self.comandos = []
        self.buscas = []
        self.fetches = []
        self._untagged = {}
        ImapFalso.instancias.append(self)

    def login(self, usuario, senha):
        self.comandos.append(("login", usuario))
        if ImapFalso.erro_login:
            raise imaplib.IMAP4.error(ImapFalso.erro_login)
        return ("OK", [b"logged in"])

    def select(self, caixa="INBOX", readonly=False):
        self.comandos.append(("select", caixa, readonly))
        self._untagged["UIDVALIDITY"] = [str(ImapFalso.uidvalidity).encode()]
        return ("OK", [str(len(ImapFalso.mensagens)).encode()])

    def response(self, code):
        code = code.upper()
        return code, self._untagged.pop(code, [None])

    def uid(self, comando, *args):
        comando = comando.upper()
        if comando == "SEARCH":
            self.buscas.append(" ".join(args))
            uids = sorted(ImapFalso.mensagens)
            if args[0] == "UID":
                inicio = int(args[1].split(":")[0])
                # como o Gmail: "N:*" sempre devolve ao menos a ultima mensagem
                achados = [u for u in uids if u >= inicio] or uids[-1:]
            else:
                achados = uids
            return ("OK", [" ".join(str(u) for u in achados).encode()])
        if comando == "FETCH":
            self.fetches.append(" ".join(args))
            dados = []
            for u in args[0].split(","):
                raw = ImapFalso.mensagens[int(u)]
                dados.append((f"1 (UID {u} BODY[] {{{len(raw)}}}".encode(), raw))
                dados.append(b")")
            return ("OK", dados)
        raise AssertionError(f"comando inesperado: {comando}")

    def logout(self):
        self.comandos.append(("logout",))
        return ("BYE", [b"bye"])


@pytest.fixture
def imap_falso(monkeypatch):
    ImapFalso.mensagens = {u: montar(u, assunto=f"Assunto {u}") for u in range(41, 44)}
    ImapFalso.uidvalidity = 7
    ImapFalso.erro_login = None
    ImapFalso.instancias = []
    monkeypatch.setenv("GMAIL_ENDERECO", "eu@gmail.com")
    monkeypatch.setenv("GMAIL_SENHA_APP", "abcdefghijklmnop")
    monkeypatch.setattr(imaplib, "IMAP4_SSL", ImapFalso)

    class Acesso:
        mensagens = ImapFalso.mensagens

        @property
        def ultimo(self):
            return ImapFalso.instancias[-1]

        def __getattr__(self, nome):
            return getattr(self.ultimo, nome)

    return Acesso()


def test_abre_a_caixa_so_leitura_e_usa_peek(imap_falso):
    gmail_imap.buscar_novos(None, None, 20)
    assert ("select", "INBOX", True) in imap_falso.comandos
    assert imap_falso.fetches
    assert all("BODY.PEEK[]" in c for c in imap_falso.fetches)
    assert imap_falso.ultimo.host == "imap.gmail.com" and imap_falso.ultimo.port == 993
    assert ("logout",) in imap_falso.comandos


def test_primeira_vez_busca_ultimas_24h_da_aba_principal(imap_falso):
    gmail_imap.buscar_novos(None, None, 20)
    assert 'X-GM-RAW "category:primary newer_than:1d"' in imap_falso.buscas[0]


def test_depois_busca_a_partir_do_ultimo_uid(imap_falso):
    gmail_imap.buscar_novos(40, 7, 20)
    assert "UID 41:*" in imap_falso.buscas[0]
    assert 'X-GM-RAW "category:primary"' in imap_falso.buscas[0]
    assert "newer_than" not in imap_falso.buscas[0]


def test_nao_devolve_o_proprio_ultimo_uid(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[40] = montar(40)
    r = gmail_imap.buscar_novos(40, 7, 20)
    assert r["emails"] == []
    assert r["fora"] == 0
    assert r["ultimo_uid"] is None
    assert r["uidvalidity"] == 7
    assert imap_falso.fetches == []


def test_uidvalidity_diferente_recomeca_pelas_24h(imap_falso):
    r = gmail_imap.buscar_novos(40, 999, 20)
    assert "newer_than:1d" in imap_falso.buscas[0]
    assert "UID 41:*" not in imap_falso.buscas[0]
    assert r["uidvalidity"] == 7


def test_limite_devolve_os_mais_recentes_e_conta_os_de_fora(imap_falso):
    imap_falso.mensagens.clear()
    for u in range(1, 61):
        imap_falso.mensagens[u] = montar(u)
    r = gmail_imap.buscar_novos(None, None, 20)
    assert [e["uid"] for e in r["emails"]] == list(range(60, 40, -1))
    assert r["fora"] == 40
    assert r["ultimo_uid"] == 60


def test_campos_do_email(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[5] = montar(5, assunto="Oi", corpo="ola mundo")
    e = gmail_imap.buscar_novos(None, None, 20)["emails"][0]
    assert e["uid"] == 5
    assert e["remetente"] == "Ana <ana@exemplo.com>"
    assert e["assunto"] == "Oi"
    assert e["corpo"].strip() == "ola mundo"
    assert e["data"].startswith("2026-12-09T10:00:00") and "-03:00" in e["data"]


def test_data_ausente_ou_invalida_fica_vazia(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[1] = montar(1, data=None)
    imap_falso.mensagens[2] = montar(2, data="isso nao e data")
    emails = gmail_imap.buscar_novos(None, None, 20)["emails"]
    assert [e["data"] for e in emails] == ["", ""]


def test_fetch_com_uid_no_fim_da_resposta(imap_falso, monkeypatch):
    """O servidor pode mandar o UID depois do corpo: (b'1 (BODY[] {n}', raw), b' UID 41)'."""
    imap_falso.mensagens.clear()
    imap_falso.mensagens[41] = montar(41)

    original = ImapFalso.uid

    def uid(self, comando, *args):
        if comando.upper() == "FETCH":
            raw = ImapFalso.mensagens[41]
            return ("OK", [(f"1 (BODY[] {{{len(raw)}}}".encode(), raw), b" UID 41)"])
        return original(self, comando, *args)

    monkeypatch.setattr(ImapFalso, "uid", uid)
    assert gmail_imap.buscar_novos(None, None, 20)["emails"][0]["uid"] == 41


def test_html_vira_texto_sem_script(imap_falso):
    imap_falso.mensagens.clear()
    html = "<html><head><style>p{color:red}</style></head><body><script>alert(1)</script><p>Ola <b>mundo</b></p><p>Segunda</p></body></html>"
    imap_falso.mensagens[1] = montar(1, corpo=None, html=html)
    corpo = gmail_imap.buscar_novos(None, None, 20)["emails"][0]["corpo"]
    assert "Ola mundo" in corpo and "Segunda" in corpo
    assert "alert" not in corpo and "color" not in corpo and "<" not in corpo


def test_prefere_text_plain_quando_ha_os_dois(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[1] = montar(1, corpo="versao simples", html="<p>versao html</p>")
    corpo = gmail_imap.buscar_novos(None, None, 20)["emails"][0]["corpo"]
    assert "versao simples" in corpo and "html" not in corpo


def test_assunto_codificado_e_iso_8859_1_ficam_legiveis(imap_falso):
    imap_falso.mensagens.clear()
    codificado = (b"From: =?UTF-8?B?Sm/Do28=?= <j@x.com>\r\n"
                  b"Subject: =?UTF-8?B?UmV1bmnDo28=?=\r\n"
                  b"Date: Tue, 09 Dec 2026 10:00:00 +0000\r\n"
                  b"Content-Type: text/plain; charset=ISO-8859-1\r\n"
                  b"Content-Transfer-Encoding: 8bit\r\n\r\nOl\xe1 tudo bem\r\n")
    imap_falso.mensagens[1] = codificado
    e = gmail_imap.buscar_novos(None, None, 20)["emails"][0]
    assert e["assunto"] == "Reunião"
    assert e["remetente"] == "João <j@x.com>"
    assert "Olá tudo bem" in e["corpo"]


def test_email_sem_corpo_tem_corpo_vazio(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[1] = montar(1, corpo=None)
    assert gmail_imap.buscar_novos(None, None, 20)["emails"][0]["corpo"] == ""


def test_corpo_cortado_em_2000_caracteres(imap_falso):
    imap_falso.mensagens.clear()
    imap_falso.mensagens[1] = montar(1, corpo="a" * 5000)
    assert len(gmail_imap.buscar_novos(None, None, 20)["emails"][0]["corpo"]) == 2000


def test_senha_errada_vira_credenciais_invalidas(imap_falso):
    ImapFalso.erro_login = "[AUTHENTICATIONFAILED] Invalid credentials (Failure)"
    with pytest.raises(gmail_imap.CredenciaisInvalidas):
        gmail_imap.buscar_novos(None, None, 20)
    with pytest.raises(gmail_imap.CredenciaisInvalidas):
        gmail_imap.testar_conexao()


def test_imap_desativado_vira_imap_desligado(imap_falso):
    ImapFalso.erro_login = "[ALERT] IMAP access is disabled for your account"
    with pytest.raises(gmail_imap.ImapDesligado):
        gmail_imap.testar_conexao()


def test_sem_rede_vira_sem_conexao(monkeypatch):
    monkeypatch.setenv("GMAIL_ENDERECO", "eu@gmail.com")
    monkeypatch.setenv("GMAIL_SENHA_APP", "abcdefghijklmnop")

    def falha(*a, **k):
        raise socket.gaierror("sem dns")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", falha)
    with pytest.raises(gmail_imap.SemConexao):
        gmail_imap.buscar_novos(None, None, 20)
    with pytest.raises(gmail_imap.SemConexao):
        gmail_imap.testar_conexao()


def test_testar_conexao_faz_login_e_logout(imap_falso):
    gmail_imap.testar_conexao()
    assert [c[0] for c in imap_falso.comandos] == ["login", "logout"]


def test_configurado(monkeypatch):
    monkeypatch.setenv("GMAIL_ENDERECO", "eu@gmail.com")
    monkeypatch.setenv("GMAIL_SENHA_APP", "")
    assert gmail_imap.configurado() is False
    monkeypatch.setenv("GMAIL_SENHA_APP", "x")
    assert gmail_imap.configurado() is True
