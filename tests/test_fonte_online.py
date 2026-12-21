"""Busca na Wikipédia online (API pública, sem chave)."""
import pytest
import requests

from app import fonte_online


class _Resposta:
    def __init__(self, status, dados):
        self.status_code, self._dados = status, dados

    def json(self):
        return self._dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


@pytest.fixture
def chamadas(monkeypatch):
    feitas = []

    def get(url, params=None, headers=None, timeout=None):
        feitas.append({"url": url, "params": params or {}, "headers": headers or {}, "timeout": timeout})
        if "search/page" in url:
            return _Resposta(200, {"pages": [{"key": "Dom_Casmurro", "title": "Dom Casmurro"}]})
        return _Resposta(200, {"title": "Dom Casmurro",
                               "extract": "Dom Casmurro é um romance de Machado de Assis, publicado em 1899."})

    monkeypatch.setattr(fonte_online.requests, "get", get)
    return feitas


def test_busca_e_resumo(chamadas):
    assert fonte_online.buscar("escreveu Dom Casmurro") == [{
        "titulo": "Dom Casmurro",
        "texto": "Dom Casmurro é um romance de Machado de Assis, publicado em 1899.",
        "url": "https://pt.wikipedia.org/wiki/Dom_Casmurro",
        "tipo": "online",
    }]


def test_so_os_termos_saem(chamadas):
    fonte_online.buscar("escreveu Dom Casmurro")
    busca = chamadas[0]
    assert busca["url"].startswith("https://pt.wikipedia.org/")
    assert busca["params"]["q"] == "escreveu Dom Casmurro"
    assert all("Quem" not in str(c) for c in chamadas)


def test_user_agent_sem_dados_pessoais(chamadas):
    fonte_online.buscar("Dom Casmurro")
    for c in chamadas:
        agente = c["headers"]["User-Agent"]
        assert agente.startswith("Zane/") and "@" not in agente


def test_tempo_limite_total(chamadas):
    fonte_online.buscar("Dom Casmurro")
    assert all(0 < c["timeout"] <= 4 for c in chamadas)


@pytest.mark.parametrize("falha", [requests.ConnectionError("sem rede"), requests.Timeout("lento"), 429, 500])
def test_sem_internet_timeout_ou_erro_http_devolve_vazio(monkeypatch, falha):
    def get(url, params=None, headers=None, timeout=None):
        if isinstance(falha, int):
            return _Resposta(falha, {})
        raise falha

    monkeypatch.setattr(fonte_online.requests, "get", get)
    assert fonte_online.buscar("Dom Casmurro") == []


def test_termos_vazios_nao_chama(chamadas):
    assert fonte_online.buscar("  ") == []
    assert chamadas == []


def test_prazo_total_vale_mesmo_com_rede_travada(monkeypatch):
    """Revisão final: DNS travado ou resposta lenta não pode passar de ~4 s."""
    import time as _time
    monkeypatch.setattr(fonte_online, "TEMPO_TOTAL_S", 0.3)

    def trava(url, params=None, headers=None, timeout=None):
        _time.sleep(2)
        return _Resposta(200, {"pages": []})

    monkeypatch.setattr(fonte_online.requests, "get", trava)
    inicio = _time.monotonic()
    assert fonte_online.buscar("Dom Casmurro") == []
    assert _time.monotonic() - inicio < 1.0
