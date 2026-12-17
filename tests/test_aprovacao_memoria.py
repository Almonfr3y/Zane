"""
Memória e cache só com 👍 (respostas do modelo local).

Resposta de texto do Ollama não vai sozinha para a memória nem para o
cache: só depois de um 👍, e só se a pergunta se sustenta sozinha (não
depende da pergunta anterior nem do momento).
👎 tira da memória e do cache na hora. Memória vetorial simulada.
"""
import pytest

from app import config, external_ai, ia_local, memory, motor_claude, orchestrator, response_cache, self_improvement
from app.database import get_command_log, get_connection


class MemoriaFalsa:
    def __init__(self):
        self.itens = {}  # id -> {"pergunta", "resposta", "metadata"}
        self.ajustes = []
        self._seq = 0

    def remember(self, text, metadata=None, doc_id=None, pergunta=None):
        self._seq += 1
        doc_id = doc_id or f"m{self._seq}"
        self.itens[doc_id] = {"pergunta": pergunta, "resposta": text, "metadata": dict(metadata or {})}
        return doc_id

    def recall(self, query, n_results=3):
        return [
            {"id": i, "text": m["resposta"], "pergunta": m["pergunta"], "metadata": m["metadata"],
             "distance": 0.0 if m["pergunta"] == query else 0.9}
            for i, m in self.itens.items()
        ][:n_results]

    def ids_da_pergunta(self, pergunta, origem=None):
        return [i for i, m in self.itens.items()
                if m["pergunta"] == pergunta and (origem is None or m["metadata"].get("origem") == origem)]

    def metadados(self, doc_id):
        item = self.itens.get(doc_id)
        return dict(item["metadata"]) if item else None

    def esquecer(self, doc_id):
        return self.itens.pop(doc_id, None) is not None

    def adjust_trust(self, doc_id, rating, forget_after_negatives=3):
        self.ajustes.append((doc_id, rating))
        return {"status": "updated", "id": doc_id}


@pytest.fixture
def mem(banco_temporario, monkeypatch):
    falsa = MemoriaFalsa()
    for nome in ("remember", "recall", "ids_da_pergunta", "metadados", "esquecer", "adjust_trust"):
        monkeypatch.setattr(memory, nome, getattr(falsa, nome))
    monkeypatch.setattr(external_ai, "ask_external_ai", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    config.set_setting("autocritica_ativa", "false")
    config.set_setting("roteamento_inteligente_ativo", "false")
    return falsa


@pytest.fixture
def modelo(monkeypatch):
    estado = {"resposta": "Machado de Assis."}
    monkeypatch.setattr(ia_local, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": estado["resposta"], "chamadas": []})
    return estado


def _cache_tem(texto):
    return response_cache.get_cached(texto) is not None


# ---------- resposta do Ollama não é guardada sozinha ----------

def test_resposta_do_ollama_nao_vai_para_memoria_nem_cache(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert r["source"] == "ia_local"
    assert mem.itens == {}
    assert not _cache_tem("Quem escreveu Dom Casmurro?")
    assert get_command_log(r["command_id"])["memory_id"] is None


def test_command_log_guarda_modelo_e_se_usou_historico(mem, modelo):
    config.set_setting("modelo_ollama", "qwen2.5:1.5b")
    r1 = orchestrator.handle_command("Quem escreveu Dom Casmurro?", "c1")
    r2 = orchestrator.handle_command("e quando ele nasceu?", "c1")
    l1, l2 = get_command_log(r1["command_id"]), get_command_log(r2["command_id"])
    assert (l1["usou_historico"], l1["modelo"]) == (0, "qwen2.5:1.5b")
    assert l2["usou_historico"] == 1


# ---------- 👍 ----------

def test_joinha_guarda_na_memoria_e_no_cache(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    resultado = self_improvement.record_feedback(r["command_id"], 1)

    assert resultado["memoria"]["status"] == "aprendida"
    (doc_id, item), = mem.itens.items()
    assert item["pergunta"] == "Quem escreveu Dom Casmurro?"
    assert item["resposta"] == "Machado de Assis."
    assert item["metadata"]["origem"] == "ia_local"
    assert get_command_log(r["command_id"])["memory_id"] == doc_id

    de_novo = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert de_novo["source"] == "cache_hit" and de_novo["response"] == "Machado de Assis."
    assert "memory_id" not in de_novo and "origem" not in de_novo


def test_joinha_duas_vezes_nao_duplica(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)
    self_improvement.record_feedback(r["command_id"], 1)
    assert len(mem.itens) == 1


@pytest.mark.parametrize("pergunta", [
    "e quando ele nasceu?", "E a do Canadá?", "e, no Japão?", "quais livros ela escreveu?", "onde fica isso?",
    "quantas pessoas moram lá?", "quantas pessoas moram la?", "o que tem lá em cima?", "qual a altura dele?",
    "quem construiu aquela torre?", "o que aconteceu nesse ano?", "a Argentina também?", "e o Brasil tambem?",
    "faz o mesmo com o Peru", "and the one in Canada?", "when was he born?", "how big is it?",
])
def test_joinha_em_pergunta_que_depende_da_anterior_nao_vira_memoria(mem, modelo, pergunta):
    orchestrator.handle_command("Quem escreveu Dom Casmurro?", "c1")
    r = orchestrator.handle_command(pergunta, "c1")
    resultado = self_improvement.record_feedback(r["command_id"], 1)
    assert resultado["memoria"] == {"status": "nao_guardada", "motivo": "depende_da_anterior"}
    assert mem.itens == {}
    assert not _cache_tem(pergunta)


@pytest.mark.parametrize("pergunta", [
    "Qual a capital da Austrália?", "É verdade que o Sol é uma estrela?", "Qual a altitude de La Paz?",
    "E-mail e carta são a mesma coisa?", "Qual a diferença entre café e chá?", "Who wrote Hamlet?",
])
def test_joinha_no_meio_da_conversa_guarda_se_a_pergunta_se_sustenta(mem, modelo, pergunta):
    orchestrator.handle_command("Quem escreveu Dom Casmurro?", "c1")
    r = orchestrator.handle_command(pergunta, "c1")
    assert get_command_log(r["command_id"])["usou_historico"] == 1
    assert self_improvement.record_feedback(r["command_id"], 1)["memoria"]["status"] == "aprendida"
    # Em outra conversa, a mesma pergunta já vem do cache.
    assert orchestrator.handle_command(pergunta, "c2")["source"] == "cache_hit"


def test_joinha_no_meio_da_conversa_ainda_barra_palavra_de_momento(mem, modelo):
    orchestrator.handle_command("Quem escreveu Dom Casmurro?", "c1")
    r = orchestrator.handle_command("qual o dólar agora", "c1")
    resultado = self_improvement.record_feedback(r["command_id"], 1)
    assert resultado["memoria"] == {"status": "nao_guardada", "motivo": "depende_do_momento"}


@pytest.mark.parametrize("pergunta", [
    "que dia é hoje?", "Que horas são?", "vai chover amanhã", "e ontem, choveu?", "qual o dólar agora",
    "o que eu fiz esta semana?", "what time is it?", "what day is today",
])
def test_joinha_em_pergunta_que_depende_do_momento_nao_vira_memoria(mem, modelo, pergunta):
    r = orchestrator.handle_command(pergunta)
    resultado = self_improvement.record_feedback(r["command_id"], 1)
    assert resultado["memoria"]["status"] == "nao_guardada"
    assert mem.itens == {}


@pytest.mark.parametrize("pergunta", ["Qual a capital da Austrália?", "como faço pão caseiro", "Who wrote Hamlet?"])
def test_pergunta_que_se_sustenta_sozinha_vira_memoria(mem, modelo, pergunta):
    r = orchestrator.handle_command(pergunta)
    assert self_improvement.record_feedback(r["command_id"], 1)["memoria"]["status"] == "aprendida"


# ---------- 👎 ----------

def test_trocar_joinha_por_negativo_apaga_memoria_e_cache(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)
    resultado = self_improvement.record_feedback(r["command_id"], -1)
    assert resultado["memoria"]["status"] == "esquecida"
    assert mem.itens == {}
    assert not _cache_tem("Quem escreveu Dom Casmurro?")
    assert get_command_log(r["command_id"])["memory_id"] is None


def test_negativo_e_depois_joinha_vale_o_ultimo(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], -1)
    self_improvement.record_feedback(r["command_id"], 1)
    assert len(mem.itens) == 1


def test_negativo_numa_resposta_da_memoria_aprendida_esquece_na_hora(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)
    response_cache.set_cached("outra coisa", "x")  # o cache não interfere
    with get_connection() as conn:
        conn.execute("DELETE FROM response_cache WHERE pergunta_original = ?", ("Quem escreveu Dom Casmurro?",))
        conn.commit()

    da_memoria = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert da_memoria["source"] == "memory_hit"
    resultado = self_improvement.record_feedback(da_memoria["command_id"], -1)
    assert resultado["memoria"]["status"] == "esquecida"
    assert mem.itens == {}
    assert mem.ajustes == []


def test_negativo_numa_resposta_do_cache_apaga_cache_e_memoria(mem, modelo):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)
    do_cache = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert do_cache["source"] == "cache_hit"

    self_improvement.record_feedback(do_cache["command_id"], -1)
    assert mem.itens == {}
    assert not _cache_tem("Quem escreveu Dom Casmurro?")


def test_memoria_antiga_de_outra_origem_segue_a_regra_de_confianca(mem, modelo):
    mem.remember("Paris.", metadata={"origem": "ia_externa"}, pergunta="capital da França")
    r = orchestrator.handle_command("capital da França")
    assert r["source"] == "memory_hit"
    self_improvement.record_feedback(r["command_id"], -1)
    assert len(mem.itens) == 1
    assert mem.ajustes == [("m1", -1)]


# ---------- Claude continua como antes ----------

def test_resposta_do_claude_continua_indo_para_memoria_e_cache(mem, monkeypatch):
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(external_ai, "chave_configurada", lambda: True)
    monkeypatch.setattr(motor_claude, "conversar",
                        lambda prompt, system, tools, historico=None: {"conteudo": "Canberra.", "chamadas": []})
    orchestrator.handle_command("Qual a capital da Austrália?")
    assert len(mem.itens) == 1
    assert _cache_tem("Qual a capital da Austrália?")


def test_joinha_com_memoria_indisponivel_ainda_guarda_no_cache(mem, modelo, monkeypatch):
    def quebrada(*a, **k):
        raise RuntimeError("sem internet para baixar o modelo de embeddings")

    monkeypatch.setattr(memory, "remember", quebrada)
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    resultado = self_improvement.record_feedback(r["command_id"], 1)
    assert resultado["memoria"]["status"] == "aprendida"
    assert resultado["memoria"]["aviso"] == "memoria_indisponivel"
    assert _cache_tem("Quem escreveu Dom Casmurro?")


def test_negativo_com_memoria_indisponivel_ainda_tira_do_cache(mem, modelo, monkeypatch):
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)

    def quebrada(*a, **k):
        raise RuntimeError("chroma fora")

    monkeypatch.setattr(memory, "esquecer", quebrada)
    self_improvement.record_feedback(r["command_id"], -1)
    assert not _cache_tem("Quem escreveu Dom Casmurro?")


def test_negativo_tira_do_cache_aprovacao_feita_sem_memoria(mem, modelo, monkeypatch):
    lembrar = memory.remember
    monkeypatch.setattr(memory, "remember", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fora")))
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r["command_id"], 1)
    assert _cache_tem("Quem escreveu Dom Casmurro?")
    monkeypatch.setattr(memory, "remember", lembrar)

    do_cache = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert do_cache["source"] == "cache_hit"
    self_improvement.record_feedback(do_cache["command_id"], -1)
    assert not _cache_tem("Quem escreveu Dom Casmurro?")



def test_joinhas_simultaneos_no_mesmo_comando_guardam_uma_vez_so(mem, modelo, monkeypatch):
    import threading
    import time

    lembrar = mem.remember

    def lento(*a, **k):
        time.sleep(0.2)  # como o primeiro download do modelo de embeddings
        return lembrar(*a, **k)

    monkeypatch.setattr(memory, "remember", lento)
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    threads = [threading.Thread(target=self_improvement.record_feedback, args=(r["command_id"], 1)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(mem.itens) == 1


def test_mesma_pergunta_aprovada_em_duas_conversas_fica_uma_memoria(mem, modelo):
    r1 = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    modelo["resposta"] = "Machado de Assis, em 1899."
    r2 = orchestrator.handle_command("Quem escreveu Dom Casmurro?", "outra")
    response_cache.remover("Quem escreveu Dom Casmurro?")
    self_improvement.record_feedback(r1["command_id"], 1)
    self_improvement.record_feedback(r2["command_id"], 1)
    (item,) = mem.itens.values()
    assert item["resposta"] == "Machado de Assis, em 1899."  # a aprovação mais recente substitui


def test_negativo_apaga_todas_as_copias_aprovadas_da_pergunta(mem, modelo):
    mem.remember("Machado.", metadata={"origem": "ia_local"}, pergunta="Quem escreveu Dom Casmurro?")
    mem.remember("Machado!", metadata={"origem": "ia_local"}, pergunta="Quem escreveu Dom Casmurro?")
    mem.remember("de outra origem", metadata={"origem": "ia_externa"}, pergunta="Quem escreveu Dom Casmurro?")
    r = orchestrator.handle_command("Quem escreveu Dom Casmurro?")
    assert r["source"] == "memory_hit"
    self_improvement.record_feedback(r["command_id"], -1)
    assert [m["metadata"]["origem"] for m in mem.itens.values()] == ["ia_externa"]
