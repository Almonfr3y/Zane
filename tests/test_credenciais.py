"""
Testes da gravação no .env (app/env_arquivo.py) e das rotas /credenciais.
"""
import pytest
from fastapi.testclient import TestClient

from app import env_arquivo, gmail_imap, licensing, rate_limit

CHAVE_LOCAL = "chave-local-teste"
HEADERS = {"X-API-Key": CHAVE_LOCAL}
SEGREDOS = ["abcdefghijklmnop", "GOCSPX-segredo123", "123-abc.apps.googleusercontent.com"]


@pytest.fixture
def cliente(banco_temporario, monkeypatch, tmp_path):
    monkeypatch.setattr(
        licensing,
        "verificar_licenca_do_ambiente",
        lambda: {"valida": True, "motivo": "ok", "cliente": "Teste", "expira_em": None},
    )
    monkeypatch.setenv("API_KEY", CHAVE_LOCAL)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    for nome in ("GMAIL_ENDERECO", "GMAIL_SENHA_APP", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"):
        monkeypatch.setenv(nome, "")
    from app import main

    monkeypatch.setattr(gmail_imap, "testar_conexao", lambda: None)
    monkeypatch.setattr(main, "ENV_PATH", str(tmp_path / ".env"))
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


def test_gravar_troca_linha_existente_sem_tocar_parecidas(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "")
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-a\nAPI_KEY=x\n")
    env_arquivo.gravar("API_KEY", "y", str(env))
    assert env.read_text() == "ANTHROPIC_API_KEY=sk-a\nAPI_KEY=y\n"


def test_gravar_acrescenta_e_atualiza_ambiente(tmp_path, monkeypatch):
    monkeypatch.setenv("NOME_TESTE", "")
    env = tmp_path / ".env"
    env_arquivo.gravar("NOME_TESTE", "v", str(env))
    assert "NOME_TESTE=v" in env.read_text()
    import os
    assert os.environ["NOME_TESTE"] == "v"


def test_gravar_recusa_quebra_de_linha(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\n")
    with pytest.raises(ValueError):
        env_arquivo.gravar("B", "x\nC=2", str(env))
    assert env.read_text() == "A=1\n"


def test_senha_de_app_com_espacos_e_aceita(cliente, tmp_path):
    r = cliente.post("/credenciais", headers=HEADERS,
                     json={"gmail_endereco": "eu@gmail.com", "gmail_senha_app": "abcd efgh ijkl mnop"})
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    texto = (tmp_path / ".env").read_text()
    assert "GMAIL_SENHA_APP=abcdefghijklmnop" in texto
    assert "GMAIL_ENDERECO=eu@gmail.com" in texto


def test_credenciais_exigem_chave_local(cliente):
    assert cliente.post("/credenciais", json={"gmail_endereco": "eu@gmail.com"}).status_code == 401
    assert cliente.get("/credenciais/estado").status_code == 401


def test_senha_invalida_responde_400(cliente, tmp_path):
    r = cliente.post("/credenciais", headers=HEADERS, json={"gmail_senha_app": "123"})
    assert r.status_code == 400
    assert r.json()["detail"]
    env = tmp_path / ".env"
    assert not env.exists() or "GMAIL_SENHA_APP" not in env.read_text()


@pytest.mark.parametrize("campo,valor,trecho", [
    ("gmail_endereco", "sem-arroba", "e-mail"),
    ("gmail_senha_app", "123", "Senha de app"),
    ("google_client_id", "123.example.com", "Client ID"),
    ("google_client_secret", "tem espaco", "Client secret"),
])
def test_erro_de_validacao_tem_texto_traduzido(cliente, campo, valor, trecho):
    r = cliente.post("/credenciais", headers=HEADERS, json={campo: valor})
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert trecho in detail and not detail.startswith("[")


def test_validacao_e_tudo_ou_nada(cliente, tmp_path):
    r = cliente.post("/credenciais", headers=HEADERS,
                     json={"gmail_endereco": "eu@gmail.com", "google_client_id": "invalido"})
    assert r.status_code == 400
    env = tmp_path / ".env"
    assert not env.exists() or "GMAIL_ENDERECO" not in env.read_text()


@pytest.mark.parametrize("campo,valor", [
    ("gmail_endereco", "sem-arroba"),
    ("google_client_id", "123.example.com"),
    ("google_client_secret", "tem espaco"),
    ("google_client_secret", "quebra\nlinha"),
])
def test_campos_invalidos_respondem_400(cliente, campo, valor):
    assert cliente.post("/credenciais", headers=HEADERS, json={campo: valor}).status_code == 400


def test_estado_nunca_devolve_segredos(cliente):
    estado0 = cliente.get("/credenciais/estado", headers=HEADERS).json()
    assert estado0 == {"gmail_configurado": False, "gmail_endereco": None,
                       "google_cliente_configurado": False, "google_agenda_conectada": False}
    r = cliente.post("/credenciais", headers=HEADERS, json={
        "gmail_endereco": "eu@gmail.com",
        "gmail_senha_app": "abcdefghijklmnop",
        "google_client_id": "123-abc.apps.googleusercontent.com",
        "google_client_secret": "GOCSPX-segredo123",
    })
    assert r.status_code == 200
    resp = cliente.get("/credenciais/estado", headers=HEADERS)
    assert resp.json() == {"gmail_configurado": True, "gmail_endereco": "eu@gmail.com",
                           "google_cliente_configurado": True, "google_agenda_conectada": False}
    for segredo in SEGREDOS:
        assert segredo not in resp.text


def test_setup_da_anthropic_continua_funcionando(cliente, tmp_path):
    r = cliente.post("/setup", headers=HEADERS, json={"anthropic_api_key": "sk-abc123"})
    assert r.status_code == 200
    assert "ANTHROPIC_API_KEY=sk-abc123" in (tmp_path / ".env").read_text()
    r = cliente.post("/setup", headers=HEADERS, json={"anthropic_api_key": "sk-x\nOLLAMA_URL=y"})
    assert r.status_code == 400


def test_senha_que_o_gmail_recusa_responde_400_com_link(cliente, tmp_path, monkeypatch):
    def recusa():
        raise gmail_imap.CredenciaisInvalidas("recusada")

    monkeypatch.setattr(gmail_imap, "testar_conexao", recusa)
    r = cliente.post("/credenciais", headers=HEADERS,
                     json={"gmail_endereco": "eu@gmail.com", "gmail_senha_app": "abcdefghijklmnop"})
    assert r.status_code == 400
    assert "https://myaccount.google.com/apppasswords" in r.json()["detail"]
    assert "abcdefghijklmnop" not in r.text
    # o que foi gravado continua gravado
    assert "GMAIL_SENHA_APP=abcdefghijklmnop" in (tmp_path / ".env").read_text()


@pytest.mark.parametrize("erro,trecho", [
    (gmail_imap.ImapDesligado, "IMAP"),
    (gmail_imap.SemConexao, "conectar"),
])
def test_outras_falhas_do_gmail_respondem_400(cliente, monkeypatch, erro, trecho):
    def falha():
        raise erro("x")

    monkeypatch.setattr(gmail_imap, "testar_conexao", falha)
    r = cliente.post("/credenciais", headers=HEADERS, json={"gmail_endereco": "eu@gmail.com"})
    assert r.status_code == 400
    assert trecho in r.json()["detail"]


def test_credenciais_do_google_nao_testam_o_gmail(cliente, monkeypatch):
    def nao_deveria():
        raise AssertionError("testar_conexao nao deveria ser chamado")

    monkeypatch.setattr(gmail_imap, "testar_conexao", nao_deveria)
    r = cliente.post("/credenciais", headers=HEADERS,
                     json={"google_client_secret": "GOCSPX-segredo123"})
    assert r.status_code == 200


def test_gravar_deixa_permissao_0600_mesmo_se_o_arquivo_era_644(tmp_path):
    import os
    caminho = tmp_path / ".env"
    caminho.write_text("API_KEY=abc\n", encoding="utf-8")
    os.chmod(caminho, 0o644)
    env_arquivo.gravar("GMAIL_ENDERECO", "eu@gmail.com", str(caminho))
    assert (os.stat(caminho).st_mode & 0o777) == 0o600
    novo = tmp_path / "novo.env"
    env_arquivo.gravar("X", "1", str(novo))
    assert (os.stat(novo).st_mode & 0o777) == 0o600
    assert [p.name for p in tmp_path.iterdir() if ".tmp" in p.name] == []


def test_gravar_preserva_utf8_e_outras_linhas(tmp_path):
    caminho = tmp_path / ".env"
    caminho.write_text("API_KEY=abc\nNOME=João ação\n", encoding="utf-8")
    env_arquivo.gravar("GMAIL_ENDERECO", "eu@gmail.com", str(caminho))
    texto = caminho.read_text(encoding="utf-8")
    assert "API_KEY=abc" in texto and "NOME=João ação" in texto and "GMAIL_ENDERECO=eu@gmail.com" in texto
    env_arquivo.gravar("NOME", "Zé", str(caminho))
    texto = caminho.read_text(encoding="utf-8")
    assert "NOME=Zé" in texto and "João" not in texto and "API_KEY=abc" in texto
