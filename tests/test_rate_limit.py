"""
Testes do limite de requisições (app/rate_limit.py) - unitários e
de integração (via a API real, confirmando que o middleware está
realmente ligado aos endpoints certos).
"""
import pytest
from fastapi.testclient import TestClient

from app import rate_limit, licensing


@pytest.fixture(autouse=True)
def limpar_historico_de_rate_limit():
    """Evita que um teste 'contamine' o contador de outro - cada teste começa do zero."""
    rate_limit._historico.clear()
    yield
    rate_limit._historico.clear()


# ---------- Unitários (rápidos, sem precisar subir a API) ----------

def test_permite_requisicoes_dentro_do_limite(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    chave = "cliente-unitario-1"
    assert rate_limit.permitido(chave) is True
    assert rate_limit.permitido(chave) is True
    assert rate_limit.permitido(chave) is True


def test_bloqueia_a_partir_do_limite(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    chave = "cliente-unitario-2"
    for _ in range(3):
        assert rate_limit.permitido(chave) is True
    assert rate_limit.permitido(chave) is False
    assert rate_limit.permitido(chave) is False  # continua bloqueado, não "libera de novo"


def test_chaves_diferentes_tem_contadores_independentes(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    assert rate_limit.permitido("ip-a") is True
    assert rate_limit.permitido("ip-a") is False
    assert rate_limit.permitido("ip-b") is True  # outro "cliente", outro contador


def test_status_reflete_uso_atual(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "5")
    chave = "cliente-status"
    rate_limit.permitido(chave)
    rate_limit.permitido(chave)
    info = rate_limit.status(chave)
    assert info["usados_na_janela"] == 2
    assert info["limite_por_minuto"] == 5


# ---------- Integração (confirma que o middleware está mesmo ligado) ----------

def test_rate_limit_bloqueia_via_api_real(banco_temporario, monkeypatch):
    monkeypatch.setattr(
        licensing, "verificar_licenca_do_ambiente",
        lambda: {"valida": True, "motivo": "ok", "cliente": "t", "expira_em": None},
    )
    monkeypatch.setenv("API_KEY", "chave-rate-limit")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")

    from app.main import app
    with TestClient(app) as cliente:
        codigos = [
            cliente.get("/settings", headers={"X-API-Key": "chave-rate-limit"}).status_code
            for _ in range(5)
        ]

    assert codigos[:3] == [200, 200, 200]
    assert codigos[3] == 429
    assert codigos[4] == 429


def test_health_e_isento_de_rate_limit(banco_temporario, monkeypatch):
    monkeypatch.setattr(
        licensing, "verificar_licenca_do_ambiente",
        lambda: {"valida": True, "motivo": "ok", "cliente": "t", "expira_em": None},
    )
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")

    from app.main import app
    with TestClient(app) as cliente:
        codigos = [cliente.get("/health").status_code for _ in range(10)]

    assert all(c == 200 for c in codigos)
