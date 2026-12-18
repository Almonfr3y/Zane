"""
Preparo do modelo da memória (app/modelo_memoria.py): download com retomada e
conferência, e o que o Zane faz enquanto ele não está pronto. Um servidor HTTP
local faz o papel do site do modelo - nada aqui usa a internet.
"""
import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import config, ia_local, memory, modelo_memoria as mm, orchestrator, response_cache, self_improvement
from app.database import get_command_log, get_recent_errors
from tests.test_memory import EmbeddingFalso

GRANDE = bytes(range(256)) * 4000  # ~1 MB
PEQUENO = b'{"a": 1}'


@pytest.fixture
def site(monkeypatch):
    estado = {"pedidos": [], "cortar_em": None, "conteudo": {"grande.onnx": GRANDE, "config.json": PEQUENO}, "range": True}

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            nome = self.path.rsplit("/", 1)[1]
            faixa = self.headers.get("Range")
            estado["pedidos"].append((nome, faixa))
            dados = estado["conteudo"][nome]
            inicio = int(faixa.split("=")[1].rstrip("-")) if faixa and estado["range"] else 0
            self.send_response(206 if inicio else 200)
            self.send_header("Content-Length", str(len(dados) - inicio))
            self.end_headers()
            fim = len(dados)
            if nome == "grande.onnx" and estado["cortar_em"]:
                fim, estado["cortar_em"] = estado["cortar_em"], None
            self.wfile.write(dados[inicio:fim])

        def log_message(self, *a):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setattr(mm, "URL_BASE", f"http://127.0.0.1:{servidor.server_port}")
    monkeypatch.setattr(mm, "ARQUIVOS", {
        "config.json": (len(PEQUENO), hashlib.sha256(PEQUENO).hexdigest()),
        "grande.onnx": (len(GRANDE), hashlib.sha256(GRANDE).hexdigest()),
    })
    yield estado
    servidor.shutdown()


@pytest.fixture(autouse=True)
def _estado_limpo(monkeypatch):
    monkeypatch.setattr(mm, "_modelo", None)
    monkeypatch.setattr(mm, "_thread", None)
    monkeypatch.setattr(mm, "_estado", {"baixado": 0, "total": 0, "erro": None})


# ---------- download ----------

def test_baixa_confere_e_mostra_o_progresso(site, tmp_path):
    mm._baixar(str(tmp_path))
    destino = tmp_path / mm.PASTA
    assert (destino / "grande.onnx").read_bytes() == GRANDE
    assert not list(destino.glob("*.parte"))
    total = len(GRANDE) + len(PEQUENO)
    s = mm.status()
    assert (s["baixado"], s["total"], s["pronta"]) == (total, total, False)


def test_continua_de_onde_parou(site, tmp_path):
    site["cortar_em"] = 600_000
    with pytest.raises(Exception):
        mm._baixar(str(tmp_path))
    parte = tmp_path / mm.PASTA / "grande.onnx.parte"
    guardado = parte.stat().st_size
    assert 0 < guardado <= 600_000
    site["pedidos"].clear()
    mm._baixar(str(tmp_path))
    assert site["pedidos"] == [("grande.onnx", f"bytes={guardado}-")]
    assert (tmp_path / mm.PASTA / "grande.onnx").read_bytes() == GRANDE


def test_servidor_sem_retomada_recomeca_o_arquivo(site, tmp_path):
    site["range"] = False
    (tmp_path / mm.PASTA).mkdir()
    (tmp_path / mm.PASTA / "grande.onnx.parte").write_bytes(b"x" * 1000)
    mm._baixar(str(tmp_path))
    assert (tmp_path / mm.PASTA / "grande.onnx").read_bytes() == GRANDE


def test_arquivo_adulterado_e_recusado(site, tmp_path):
    site["conteudo"]["grande.onnx"] = GRANDE[:-1] + b"!"
    with pytest.raises(mm.DownloadInvalido):
        mm._baixar(str(tmp_path))
    assert not (tmp_path / mm.PASTA / "grande.onnx").exists()
    assert not (tmp_path / mm.PASTA / "grande.onnx.parte").exists()


def test_sem_internet_registra_o_erro_e_tenta_de_novo(site, tmp_path, monkeypatch):
    monkeypatch.delenv("ZANE_PREPARAR_MEMORIA", raising=False)
    monkeypatch.setattr(mm, "ESPERA_ENTRE_TENTATIVAS_S", 0.05)
    tentativas, pronto = [], threading.Event()

    def carregar(pasta):
        return "modelo" if len(tentativas) >= 2 else None

    def baixar(pasta):
        tentativas.append(mm.status()["erro"])
        if len(tentativas) == 1:
            raise OSError("sem rede")

    monkeypatch.setattr(mm, "_carregar_do_disco", carregar)
    monkeypatch.setattr(mm, "_baixar", baixar)
    mm.preparar_em_segundo_plano(str(tmp_path), pronto.set)
    assert pronto.wait(3)
    assert tentativas == [None, "sem rede"]
    assert mm.status() == {"pronta": True, "baixado": 0, "total": 0, "erro": None}


def test_pedir_o_modelo_enquanto_prepara_nao_espera(tmp_path, monkeypatch):
    monkeypatch.delenv("ZANE_PREPARAR_MEMORIA", raising=False)
    soltar = threading.Event()
    monkeypatch.setattr(mm, "_carregar_do_disco", lambda pasta: soltar.wait(3) and "modelo")
    mm.preparar_em_segundo_plano(str(tmp_path))
    inicio = time.time()
    with pytest.raises(mm.MemoriaPreparando):
        mm.obter(str(tmp_path))
    assert time.time() - inicio < 1
    soltar.set()
    mm._thread.join(3)
    assert mm.obter(str(tmp_path)) == "modelo"


# ---------- o Zane enquanto a memória é preparada ----------

class EmbeddingQueDemora(EmbeddingFalso):
    pronto = False

    def __call__(self, input):
        if not EmbeddingQueDemora.pronto:
            raise mm.MemoriaPreparando()
        return super().__call__(input)

    @staticmethod
    def build_from_config(config):
        return EmbeddingQueDemora()


@pytest.fixture
def preparando(banco_temporario, tmp_path, monkeypatch):
    EmbeddingQueDemora.pronto = False
    monkeypatch.setattr(memory, "MEMORY_PATH", str(tmp_path / "memory"))
    monkeypatch.setattr(memory, "_embedding_function", EmbeddingQueDemora())
    monkeypatch.setattr(memory, "_client", None)
    monkeypatch.setattr(memory, "_collection", None)
    estado = {"resposta": "Canberra."}
    monkeypatch.setattr(ia_local, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": estado["resposta"], "chamadas": []})
    return estado


def _perguntar(texto="Qual a capital da Austrália?"):
    return orchestrator.handle_command(texto)["command_id"]


def test_joinha_durante_o_preparo_entra_na_memoria_depois(preparando):
    cid = _perguntar()
    r = self_improvement.record_feedback(cid, 1)
    assert r["memoria"]["aviso"] == "memoria_indisponivel"
    assert get_command_log(cid)["memoria_pendente"] == 1
    assert response_cache.get_cached("Qual a capital da Austrália?") is not None
    assert get_recent_errors() == []  # preparar não é erro

    EmbeddingQueDemora.pronto = True
    self_improvement.concluir_preparo_da_memoria()
    assert memory.recall("Qual a capital da Austrália?")[0]["text"] == "Canberra."
    log = get_command_log(cid)
    assert log["memoria_pendente"] == 0 and log["memory_id"]
    self_improvement.concluir_preparo_da_memoria()
    assert memory.get_collection().count() == 1


def test_negativo_durante_o_preparo_cancela_o_pendente(preparando):
    cid = _perguntar()
    self_improvement.record_feedback(cid, 1)
    self_improvement.record_feedback(cid, -1)
    EmbeddingQueDemora.pronto = True
    self_improvement.concluir_preparo_da_memoria()
    assert memory.get_collection().count() == 0


def test_joinha_que_falha_nao_apaga_a_memoria_anterior(preparando):
    EmbeddingQueDemora.pronto = True
    self_improvement.record_feedback(_perguntar(), 1)
    EmbeddingQueDemora.pronto = False
    response_cache.remover("Qual a capital da Austrália?")
    preparando["resposta"] = "É Canberra."
    self_improvement.record_feedback(_perguntar(), 1)
    assert memory.get_collection().count() == 1

    EmbeddingQueDemora.pronto = True
    self_improvement.concluir_preparo_da_memoria()
    assert [m["text"] for m in memory.recall("Qual a capital da Austrália?")] == ["É Canberra."]


def test_memorias_da_versao_antiga_sao_migradas_quando_o_modelo_fica_pronto(preparando):
    import chromadb
    antiga = chromadb.PersistentClient(path=memory.MEMORY_PATH).create_collection(
        memory.COLECAO_ANTIGA, embedding_function=EmbeddingFalso())
    antiga.add(ids=["a"], documents=["Paris"], metadatas=[{"pergunta": "capital da França"}])
    with pytest.raises(mm.MemoriaPreparando):
        memory.recall("capital da França")
    EmbeddingQueDemora.pronto = True
    self_improvement.concluir_preparo_da_memoria()
    assert memory.recall("capital da França")[0]["text"] == "Paris"


def test_resposta_do_claude_durante_o_preparo_entra_na_memoria_depois(preparando, monkeypatch):
    from app import motor_claude
    monkeypatch.setattr(motor_claude, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": "Canberra.", "chamadas": []})
    config.set_setting("motor_ia", "claude")
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")
    cid = _perguntar()
    assert get_command_log(cid)["memoria_pendente"] == 1
    EmbeddingQueDemora.pronto = True
    self_improvement.concluir_preparo_da_memoria()
    assert memory.recall("Qual a capital da Austrália?")[0]["metadata"]["origem"] == "ia_externa"


def test_rotas_durante_o_preparo(preparando):
    from fastapi.testclient import TestClient
    from app.main import app
    cliente, h = TestClient(app), {"X-API-Key": "test-api-key"}
    assert cliente.get("/memoria/status").status_code == 401
    assert cliente.get("/memoria/status", headers=h).json() == {"pronta": False, "baixado": 0, "total": 0, "erro": None}
