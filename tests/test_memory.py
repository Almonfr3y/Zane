"""
Testes da memória vetorial (app/memory.py) e das configurações ligadas a ela.

Usam o ChromaDB de verdade, mas com uma função de embedding falsa e
determinística (bag-of-words com hash) no lugar do modelo multilíngue - assim
a suíte continua 100% offline e rápida, e o que se testa é a lógica do Zane:
o que é indexado, o que é devolvido, a migração da versão anterior e os IDs.
"""
import hashlib
import math

import chromadb
import pytest
from chromadb import Documents, EmbeddingFunction, Embeddings

from app import config, i18n, memory

DIM = 64


class EmbeddingFalso(EmbeddingFunction[Documents]):
    """Cada palavra soma 1 numa posição definida pelo hash dela; vetor normalizado."""

    def __init__(self):
        pass

    def __call__(self, input: Documents) -> Embeddings:
        vetores = []
        for texto in input:
            v = [0.0] * DIM
            for palavra in texto.lower().replace("?", "").split():
                v[int(hashlib.md5(palavra.encode()).hexdigest(), 16) % DIM] += 1.0
            norma = math.sqrt(sum(x * x for x in v)) or 1.0
            vetores.append([x / norma for x in v])
        return vetores

    @staticmethod
    def name() -> str:
        return "embedding_falso_testes"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "EmbeddingFalso":
        return EmbeddingFalso()


@pytest.fixture
def memoria(tmp_path, monkeypatch):
    """Memória vazia numa pasta temporária, com o embedding falso."""
    monkeypatch.setattr(memory, "MEMORY_PATH", str(tmp_path / "memory"))
    monkeypatch.setattr(memory, "_embedding_function", EmbeddingFalso())
    monkeypatch.setattr(memory, "_client", None)
    monkeypatch.setattr(memory, "_collection", None)
    return memory


def test_indexa_a_pergunta_e_devolve_a_resposta(memoria):
    memoria.remember("Fica em Vila Velha, no Espírito Santo.", pergunta="onde fica a UVV")
    memoria.remember("É o processo em que as plantas produzem glicose.", pergunta="o que é fotossíntese")

    achado = memoria.recall("onde fica a UVV", n_results=1)[0]

    assert achado["text"] == "Fica em Vila Velha, no Espírito Santo."
    assert achado["pergunta"] == "onde fica a UVV"
    assert achado["distance"] == pytest.approx(0.0, abs=1e-6)  # pergunta idêntica


def test_usa_distancia_de_cosseno(memoria):
    memoria.remember("resposta", pergunta="alfa beta")
    distancia = memoria.recall("gama delta", n_results=1)[0]["distance"]
    # sem nenhuma palavra em comum, os vetores são ortogonais: cosseno = 1
    assert distancia == pytest.approx(1.0, abs=1e-6)


def test_sem_pergunta_indexa_o_proprio_texto(memoria):
    memoria.remember("A UVV fica em Vila Velha.")
    achado = memoria.recall("A UVV fica em Vila Velha.", n_results=1)[0]
    assert achado["text"] == "A UVV fica em Vila Velha."
    assert achado["pergunta"] is None


def test_ids_nao_se_repetem_depois_de_esquecer(memoria):
    """Antes, o id era mem_<quantidade>: esquecer uma memória e guardar outra repetia um id existente."""
    primeiro = memoria.remember("um", pergunta="pergunta um")
    memoria.remember("dois", pergunta="pergunta dois")
    for _ in range(3):
        memoria.adjust_trust(primeiro, -1)
    terceiro = memoria.remember("três", pergunta="pergunta três")

    ids = memoria.get_collection().get()["ids"]
    assert len(ids) == len(set(ids)) == 2
    assert primeiro not in ids and terceiro in ids


def test_migra_a_colecao_antiga_reindexando_pela_pergunta(tmp_path, monkeypatch):
    pasta = str(tmp_path / "memory")
    antiga = chromadb.PersistentClient(path=pasta).get_or_create_collection(
        memory.COLECAO_ANTIGA, embedding_function=EmbeddingFalso()
    )
    antiga.add(
        ids=["mem_0", "mem_1"],
        documents=["Fica em Vila Velha.", "Conhecimento sem pergunta registrada."],
        metadatas=[{"origem": "ia_externa", "pergunta": "onde fica a UVV"}, {"origem": "manual"}],
    )

    monkeypatch.setattr(memory, "MEMORY_PATH", pasta)
    monkeypatch.setattr(memory, "_embedding_function", EmbeddingFalso())
    monkeypatch.setattr(memory, "_client", None)
    monkeypatch.setattr(memory, "_collection", None)

    nova = memory.get_collection()
    assert nova.name == memory.COLECAO
    assert nova.count() == 2

    achado = memory.recall("onde fica a UVV", n_results=1)[0]
    assert achado["id"] == "mem_0"
    assert achado["text"] == "Fica em Vila Velha."
    assert achado["distance"] == pytest.approx(0.0, abs=1e-6)

    sem_pergunta = nova.get(ids=["mem_1"])
    assert sem_pergunta["documents"][0] == "Conhecimento sem pergunta registrada."
    assert sem_pergunta["metadatas"][0]["resposta"] == "Conhecimento sem pergunta registrada."

    # a coleção antiga continua lá, intacta
    assert antiga.count() == 2


def test_migracao_nao_roda_duas_vezes(tmp_path, monkeypatch):
    pasta = str(tmp_path / "memory")
    chromadb.PersistentClient(path=pasta).get_or_create_collection(
        memory.COLECAO_ANTIGA, embedding_function=EmbeddingFalso()
    ).add(ids=["mem_0"], documents=["antigo"], metadatas=[{"pergunta": "p"}])

    monkeypatch.setattr(memory, "MEMORY_PATH", pasta)
    monkeypatch.setattr(memory, "_embedding_function", EmbeddingFalso())
    for _ in range(2):
        monkeypatch.setattr(memory, "_client", None)
        monkeypatch.setattr(memory, "_collection", None)
        memory.get_collection()
    assert memory.get_collection().count() == 1


# ---------------------------------------------------------------- configurações


def test_limiar_antigo_volta_ao_padrao_uma_unica_vez(banco_temporario):
    # simula uma instância da versão anterior: limiar na escala antiga, sem marcador
    config._gravar("limiar_memoria", "0.45")
    config._gravar("_versao_memoria", "1")
    config.ensure_defaults()
    assert config.get_setting("limiar_memoria") == "0.2"

    # depois da migração, um ajuste do usuário é respeitado
    config.set_setting("limiar_memoria", "0.15")
    config.ensure_defaults()
    assert config.get_setting("limiar_memoria") == "0.15"


def test_chave_interna_fica_escondida_e_protegida(banco_temporario):
    assert "_versao_memoria" not in config.get_all_settings()
    with pytest.raises(ValueError):
        config.set_setting("_versao_memoria", "1")


@pytest.mark.parametrize("digitado, salvo", [("inglês", "en"), ("English", "en"), ("EN", "en"), ("português", "pt-BR"), ("klingon", "pt-BR")])
def test_idioma_e_normalizado_ao_salvar(banco_temporario, digitado, salvo):
    config.set_setting("idioma", digitado)
    assert config.get_setting("idioma") == salvo
    assert i18n.normalizar_locale(digitado) == salvo


def test_esquecer_e_metadados(memoria):
    doc_id = memory.remember("Canberra.", metadata={"origem": "ia_local"}, pergunta="capital da Austrália")
    assert memory.metadados(doc_id)["origem"] == "ia_local"
    assert memory.esquecer(doc_id) is True
    assert memory.metadados(doc_id) is None
    assert memory.esquecer(doc_id) is False


def test_ids_da_pergunta_filtra_por_pergunta_e_origem(memoria):
    a = memory.remember("x", metadata={"origem": "ia_local"}, pergunta="P1")
    memory.remember("y", metadata={"origem": "ia_externa"}, pergunta="P1")
    memory.remember("z", metadata={"origem": "ia_local"}, pergunta="P2")
    assert memory.ids_da_pergunta("P1", origem="ia_local") == [a]
    assert len(memory.ids_da_pergunta("P1")) == 2
