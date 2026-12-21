"""Rotas da fonte de consulta: estado, escolha, download e artigo do ZIM."""
import pytest
from fastapi.testclient import TestClient

from app import config, fonte_download, licensing, rate_limit

CHAVE_LOCAL = "chave-local-teste"
HEADERS = {"X-API-Key": CHAVE_LOCAL}


@pytest.fixture
def cliente(banco_temporario, monkeypatch, tmp_path):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente",
                        lambda: {"valida": True, "motivo": "ok", "cliente": "Teste", "expira_em": None})
    monkeypatch.setenv("API_KEY", CHAVE_LOCAL)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from app import main

    monkeypatch.setattr(main, "ENV_PATH", str(tmp_path / ".env"))
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


def test_status_padrao(cliente):
    r = cliente.get("/fonte/status", headers=HEADERS).json()
    assert r["fonte_consulta"] == "modelo"
    assert r["arquivo_existe"] is False and r["online_aceita"] is False
    assert "ativo" in r["download"]


def test_rotas_exigem_chave(cliente):
    assert cliente.get("/fonte/status").status_code in (401, 403)
    assert cliente.post("/fonte/escolher", json={"fonte": "modelo"}).status_code in (401, 403)


def test_online_exige_aceite(cliente):
    r = cliente.post("/fonte/escolher", json={"fonte": "wikipedia_online"}, headers=HEADERS)
    assert r.status_code == 400
    assert config.get_setting("fonte_consulta") == "modelo"


def test_online_com_aceite(cliente):
    r = cliente.post("/fonte/escolher", json={"fonte": "wikipedia_online", "aceito_online": True}, headers=HEADERS)
    assert r.status_code == 200
    assert config.get_setting("fonte_consulta") == "wikipedia_online"
    assert config.get_setting("fonte_online_aceita") == "true"


def test_fonte_invalida(cliente):
    assert cliente.post("/fonte/escolher", json={"fonte": "google"}, headers=HEADERS).status_code == 400


def test_usar_arquivo_valido(cliente, zim_teste):
    r = cliente.post("/fonte/usar-arquivo", json={"caminho": zim_teste}, headers=HEADERS)
    assert r.status_code == 200
    assert config.get_setting("fonte_zim_arquivo") == zim_teste
    assert config.get_setting("fonte_consulta") == "wikipedia_offline"


def test_usar_arquivo_invalido(cliente, tmp_path):
    ruim = tmp_path / "ruim.zim"
    ruim.write_bytes(b"lixo")
    for caminho in (str(ruim), str(tmp_path / "nao.zim"), str(tmp_path)):
        assert cliente.post("/fonte/usar-arquivo", json={"caminho": caminho}, headers=HEADERS).status_code == 400


def test_baixar_e_cancelar(cliente, monkeypatch):
    chamadas = []
    monkeypatch.setattr(fonte_download, "iniciar", lambda variante: chamadas.append(variante) or {"iniciado": True})
    monkeypatch.setattr(fonte_download, "cancelar", lambda: chamadas.append("cancelar"))
    assert cliente.post("/fonte/baixar", json={"variante": "resumida"}, headers=HEADERS).json() == {"iniciado": True}
    assert cliente.post("/fonte/cancelar", headers=HEADERS).status_code == 200
    assert chamadas == ["resumida", "cancelar"]
    assert cliente.post("/fonte/baixar", json={"variante": "gigante"}, headers=HEADERS).status_code == 400


def test_artigo_com_csp_sandbox(cliente, zim_teste):
    config.set_setting("fonte_zim_arquivo", zim_teste)
    r = cliente.get("/fonte/artigo/Dom_Casmurro")
    assert r.status_code == 200
    assert "Machado de Assis" in r.text
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["content-type"].startswith("text/html")
    assert cliente.get("/fonte/artigo/nao/existe").status_code == 404


def test_artigo_sem_arquivo(cliente):
    assert cliente.get("/fonte/artigo/Dom_Casmurro").status_code == 404
