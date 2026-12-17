"""
Testes de autenticação (API key) e bloqueio por licença, na API real -
sobe a aplicação FastAPI de ponta a ponta (TestClient), com a verificação
de licença "mockada" (essa parte sensível já tem sua própria suíte
dedicada em test_licensing.py - aqui o foco é como a API REAGE ao
resultado da verificação, não a criptografia em si).
"""
import pytest
from fastapi.testclient import TestClient

from app import licensing


def _licenca_valida(**overrides):
    base = {"valida": True, "motivo": "licença válida", "cliente": "Teste", "expira_em": None}
    base.update(overrides)
    return base


def _licenca_invalida(motivo="licença expirada"):
    return {"valida": False, "motivo": motivo, "cliente": None, "expira_em": None}


@pytest.fixture
def app_com_licenca_valida(banco_temporario, monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: _licenca_valida())
    monkeypatch.setenv("API_KEY", "minha-chave-de-teste")
    from app.main import app
    with TestClient(app) as cliente:
        yield cliente


def test_sem_api_key_retorna_401(app_com_licenca_valida):
    resp = app_com_licenca_valida.get("/settings")
    assert resp.status_code == 401


def test_api_key_errada_retorna_401(app_com_licenca_valida):
    resp = app_com_licenca_valida.get("/settings", headers={"X-API-Key": "chave-errada"})
    assert resp.status_code == 401


def test_api_key_correta_retorna_200(app_com_licenca_valida):
    resp = app_com_licenca_valida.get("/settings", headers={"X-API-Key": "minha-chave-de-teste"})
    assert resp.status_code == 200


def test_health_funciona_sem_api_key(app_com_licenca_valida):
    resp = app_com_licenca_valida.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_painel_web_carrega_sem_api_key(app_com_licenca_valida):
    """A página principal (/) precisa carregar mesmo sem chave - é ela que pede a chave ao usuário."""
    resp = app_com_licenca_valida.get("/")
    assert resp.status_code == 200


def test_painel_web_nao_fica_em_cache_sem_revalidar(app_com_licenca_valida):
    """Sem Cache-Control o Electron reusa a página antiga por horas e o painel
    não mostra o que mudou numa atualização (caso real: cartão "Segundo plano")."""
    resp = app_com_licenca_valida.get("/")
    assert resp.headers.get("cache-control") == "no-cache"


def test_licenca_invalida_bloqueia_endpoints_protegidos(banco_temporario, monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: _licenca_invalida())
    monkeypatch.setenv("API_KEY", "minha-chave-de-teste")
    from app.main import app
    with TestClient(app) as cliente:
        resp = cliente.get("/settings", headers={"X-API-Key": "minha-chave-de-teste"})
        assert resp.status_code == 402
        assert "motivo" in resp.json()


def test_licenca_invalida_nao_bloqueia_health_nem_license_status(banco_temporario, monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: _licenca_invalida())
    from app.main import app
    with TestClient(app) as cliente:
        assert cliente.get("/health").status_code == 200
        assert cliente.get("/license-status").status_code == 200


def test_licenca_valida_mas_api_key_errada_ainda_bloqueia(banco_temporario, monkeypatch):
    """Licença ok não é suficiente sozinha - a API key local também precisa estar certa."""
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: _licenca_valida())
    monkeypatch.setenv("API_KEY", "chave-certa")
    from app.main import app
    with TestClient(app) as cliente:
        resp = cliente.get("/settings", headers={"X-API-Key": "chave-errada"})
        assert resp.status_code == 401


def test_sem_licenca_a_api_funciona_por_padrao(banco_temporario, monkeypatch):
    monkeypatch.delenv("LICENSE_KEY", raising=False)
    monkeypatch.delenv("ZANE_EXIGIR_LICENCA", raising=False)
    monkeypatch.setenv("API_KEY", "minha-chave-de-teste")
    from app.main import app
    with TestClient(app) as cliente:
        assert cliente.get("/settings", headers={"X-API-Key": "minha-chave-de-teste"}).status_code == 200
        assert cliente.get("/settings").status_code == 401  # a chave de acesso continua valendo
