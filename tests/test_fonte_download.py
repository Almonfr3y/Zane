"""Download do arquivo ZIM da Wikipédia pelo Zane."""
import errno
import os
from collections import namedtuple

import pytest
import requests

from app import config, database, fonte_download, fonte_zim

LISTA = """<html><body>
<a href="wikipedia_pt_all_mini_2026-02.zim">wikipedia_pt_all_mini_2026-02.zim</a>
<a href="wikipedia_pt_all_mini_2026-05.zim">wikipedia_pt_all_mini_2026-05.zim</a>
<a href="wikipedia_pt_all_nopic_2026-05.zim">wikipedia_pt_all_nopic_2026-05.zim</a>
<a href="wikipedia_pt_all_maxi_2026-05.zim">wikipedia_pt_all_maxi_2026-05.zim</a>
<a href="wikipedia_en_all_mini_2026-06.zim">wikipedia_en_all_mini_2026-06.zim</a>
</body></html>"""

CONTEUDO = b"0123456789" * 30  # 300 bytes


class _Resposta:
    def __init__(self, status=200, texto="", corpo=b"", cabecalhos=None):
        self.status_code, self.text, self._corpo = status, texto, corpo
        self.headers = cabecalhos or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._corpo), 64):
            yield self._corpo[i:i + 64]

    def close(self):
        pass


@pytest.fixture
def rede(banco_temporario, monkeypatch):
    pedidos = []

    def get(url, headers=None, stream=False, timeout=None):
        pedidos.append({"url": url, "headers": headers or {}})
        if url.endswith("/"):
            return _Resposta(texto=LISTA)
        inicio = int((headers or {}).get("Range", "bytes=0-")[6:-1] or 0)
        resto = CONTEUDO[inicio:]
        return _Resposta(206 if inicio else 200, corpo=resto, cabecalhos={"Content-Length": str(len(resto))})

    monkeypatch.setattr(fonte_download.requests, "get", get)
    monkeypatch.setattr(fonte_zim, "arquivo_valido", lambda caminho: True)
    fonte_download._estado.update(ativo=False, baixado=0, total=0, erro=None, arquivo=None)
    return pedidos


def test_descobre_a_mais_nova(rede):
    assert fonte_download.descobrir_url("resumida").endswith("/wikipedia_pt_all_mini_2026-05.zim")
    assert fonte_download.descobrir_url("completa").endswith("/wikipedia_pt_all_nopic_2026-05.zim")


def test_pasta_fica_junto_do_banco(rede):
    assert fonte_download.pasta() == os.path.join(os.path.dirname(database.DB_PATH), "wikipedia")


def test_baixa_e_grava_a_configuracao(rede):
    fonte_download._executar("resumida")
    destino = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_mini_2026-05.zim")
    with open(destino, "rb") as f:
        assert f.read() == CONTEUDO
    assert not os.path.exists(destino + ".part")
    assert config.get_setting("fonte_zim_arquivo") == destino
    assert config.get_setting("fonte_consulta") == "wikipedia_offline"
    estado = fonte_download.status()
    assert not estado["ativo"] and estado["erro"] is None and estado["baixado"] == estado["total"] == 300


def test_continua_de_onde_parou(rede):
    os.makedirs(fonte_download.pasta(), exist_ok=True)
    parcial = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_mini_2026-05.zim.part")
    with open(parcial, "wb") as f:
        f.write(CONTEUDO[:100])
    fonte_download._executar("resumida")
    assert rede[-1]["headers"]["Range"] == "bytes=100-"
    with open(parcial.removesuffix(".part"), "rb") as f:
        assert f.read() == CONTEUDO


def test_servidor_sem_range_recomeca_do_zero(rede, monkeypatch):
    os.makedirs(fonte_download.pasta(), exist_ok=True)
    parcial = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_mini_2026-05.zim.part")
    with open(parcial, "wb") as f:
        f.write(b"x" * 100)
    original = fonte_download.requests.get

    def sem_range(url, headers=None, stream=False, timeout=None):
        r = original(url, headers=None, stream=stream, timeout=timeout)
        return r

    monkeypatch.setattr(fonte_download.requests, "get", sem_range)
    fonte_download._executar("resumida")
    with open(parcial.removesuffix(".part"), "rb") as f:
        assert f.read() == CONTEUDO


def test_sem_espaco_nao_comeca(rede, monkeypatch):
    Uso = namedtuple("Uso", "total used free")
    monkeypatch.setattr(fonte_download.shutil, "disk_usage", lambda p: Uso(1000, 990, 10))
    fonte_download._executar("resumida")
    estado = fonte_download.status()
    assert estado["erro"] and "espaço" in estado["erro"].lower()
    assert os.listdir(fonte_download.pasta()) == []
    assert config.get_setting("fonte_zim_arquivo") == ""


def test_sem_internet_vira_erro_claro(rede, monkeypatch):
    def falha(*a, **k):
        raise requests.ConnectionError("sem rede")

    monkeypatch.setattr(fonte_download.requests, "get", falha)
    fonte_download._executar("resumida")
    assert fonte_download.status()["erro"]
    assert not fonte_download.status()["ativo"]


def test_cancelar_guarda_o_parcial(rede, monkeypatch):
    original = _Resposta.iter_content

    def cancela_no_meio(self, chunk_size=1):
        for i, pedaco in enumerate(original(self, chunk_size)):
            if i == 1:
                fonte_download.cancelar()
            yield pedaco

    monkeypatch.setattr(_Resposta, "iter_content", cancela_no_meio)
    fonte_download._executar("resumida")
    parcial = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_mini_2026-05.zim.part")
    assert os.path.exists(parcial) and 0 < os.path.getsize(parcial) < 300
    assert config.get_setting("fonte_zim_arquivo") == ""
    assert not fonte_download.status()["ativo"]


def test_um_download_por_vez(rede, monkeypatch):
    monkeypatch.setattr(fonte_download.threading, "Thread",
                        lambda target, args=(), daemon=None: type("T", (), {"start": lambda self: None})())
    assert fonte_download.iniciar("resumida") == {"iniciado": True}
    assert fonte_download.iniciar("resumida") == {"iniciado": False}


def test_variante_invalida(rede):
    with pytest.raises(ValueError):
        fonte_download.iniciar("gigante")


def test_ao_terminar_apaga_a_outra_variante(rede):
    os.makedirs(fonte_download.pasta(), exist_ok=True)
    velho = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_nopic_2026-02.zim")
    with open(velho, "wb") as f:
        f.write(b"velho")
    fonte_download._executar("resumida")
    assert not os.path.exists(velho)


def test_parcial_completo_com_416_termina(rede, monkeypatch):
    """Revisão final: .part já completo (Zane fechou antes de renomear) → o servidor responde 416."""
    os.makedirs(fonte_download.pasta(), exist_ok=True)
    parcial = os.path.join(fonte_download.pasta(), "wikipedia_pt_all_mini_2026-05.zim.part")
    with open(parcial, "wb") as f:
        f.write(CONTEUDO)
    original = fonte_download.requests.get

    def get(url, headers=None, stream=False, timeout=None):
        if headers and headers.get("Range") == f"bytes={len(CONTEUDO)}-":
            return _Resposta(416, cabecalhos={"Content-Range": f"bytes */{len(CONTEUDO)}"})
        return original(url, headers=headers, stream=stream, timeout=timeout)

    monkeypatch.setattr(fonte_download.requests, "get", get)
    fonte_download._executar("resumida")
    assert fonte_download.status()["erro"] is None
    assert config.get_setting("fonte_zim_arquivo").endswith("wikipedia_pt_all_mini_2026-05.zim")


@pytest.mark.parametrize("numero, trecho", [(errno.ENOSPC, "disco encheu"), (errno.EACCES, "permissões")])
def test_erro_de_disco_no_meio_vira_mensagem_clara(rede, monkeypatch, numero, trecho):
    def falhar(self, chunk_size=None):
        raise OSError(numero, os.strerror(numero))
        yield
    monkeypatch.setattr(_Resposta, "iter_content", falhar)
    fonte_download._executar("resumida")
    assert trecho in fonte_download.status()["erro"]
    assert "Errno" not in fonte_download.status()["erro"]
