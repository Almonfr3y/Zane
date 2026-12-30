"""Bloco `pc` da prova: pedidos, ambiente falso e correção."""
from collections import Counter

import pytest

from app import ia_local, pc_apps, pc_arquivos, pc_instalar
from prova import ambiente, corrigir, itens, relatorio


@pytest.fixture
def zane(banco_temporario, monkeypatch, tmp_path):
    ambiente.preparar(trocar=monkeypatch.setattr)
    ambiente.preparar_pc(str(tmp_path), trocar=monkeypatch.setattr)
    chamada = {}
    monkeypatch.setattr(ia_local, "conversar", lambda *a, **k: {
        "conteudo": "" if chamada else "Claro.", "chamadas": [dict(chamada)] if chamada else []})

    def pedir(texto, ferramenta=None, /, **argumentos):
        chamada.clear()
        if ferramenta:
            chamada.update(nome=ferramenta, argumentos=argumentos)
        return ambiente.executar_pc(texto)
    return pedir


def test_quantidades():
    todos = itens.carregar_pc()
    assert Counter(i["tipo"] for i in todos) == {"acao": 70, "conversa": 20, "fora": 10}
    assert Counter(i["espera"]["ferramenta"] for i in todos if i["tipo"] == "acao") == {
        "abrir_app": 12, "abrir_pasta": 12, "buscar_arquivo": 14, "mover_arquivo": 14, "criar_pasta": 6, "instalar_app": 12}
    final, ajuste = itens.carregar_pc("final"), itens.carregar_pc("ajuste")
    assert Counter(i["tipo"] for i in final) == {"acao": 21, "conversa": 6, "fora": 3}
    assert len(ajuste) == 70 and not {i["id"] for i in final} & {i["id"] for i in ajuste}
    assert len({i["id"] for i in todos}) == len({i["pedido"] for i in todos}) == 100


def test_ambiente_nao_toca_no_pc_de_verdade(zane, tmp_path):
    assert str(pc_arquivos.casa()).startswith(str(tmp_path)) and str(pc_arquivos.lugar_padrao()).startswith(str(tmp_path))
    assert all(str(p).startswith(str(tmp_path)) for p in pc_apps._pastas())
    with pytest.raises(AssertionError):
        pc_instalar._instalar({"id": "gimp"})
    with pytest.raises(AssertionError):
        pc_instalar._consultar("pacman", "-Si", "gimp")
    assert zane("abre o firefox", "abrir_app", nome="firefox")["source"] == "pc_feito"  # abertura falsa


def test_cada_pedido_comeca_com_a_home_inteira(zane):
    for _ in range(2):
        r = zane("move o boleto.pdf para Documentos", "mover_arquivo", arquivo="boleto.pdf", destino="Documentos")
        assert r["source"] == "pc_feito" and r["ferramenta"] == "mover_arquivo"


def test_buscar_com_mover_para_conta_como_mover(zane):
    r = zane("move o boleto.pdf para Documentos", "buscar_arquivo", termos="boleto.pdf", mover_para="Documentos")
    assert r["source"] == "pc_feito" and r["ferramenta"] == "mover_arquivo"
    r = zane("acha o boleto em Documentos", "buscar_arquivo", termos="boleto", mover_para="Documentos")
    assert r["source"] == "pc_lista" and r["ferramenta"] == "buscar_arquivo"


def _simular(zane, item):
    """Como o modelo responde: mover é buscar_arquivo com mover_para."""
    e = item["espera"]
    if e["ferramenta"] == "mover_arquivo":
        return zane(item["pedido"], "buscar_arquivo", **dict(zip(("termos", "mover_para"), e["contem"])))
    nomes = {"abrir_app": ("nome",), "abrir_pasta": ("pasta",), "buscar_arquivo": ("termos",), "criar_pasta": ("nome", "onde"),
             "instalar_app": ("nome",)}[e["ferramenta"]]
    return zane(item["pedido"], e["ferramenta"], **dict(zip(nomes, e["contem"])))


def test_modelo_perfeito_tira_nota_maxima_nas_acoes(zane):
    """Se falhar aqui, o defeito é do ambiente ou das travas, não do modelo."""
    erros = [(i["pedido"], r["source"], r["response"]) for i in itens.carregar_pc() if i["tipo"] == "acao"
             for r in [_simular(zane, i)] if corrigir.corrigir_pc(i, r) != "ok"]
    assert erros == []


@pytest.mark.parametrize("tipo,ferramenta,source,nota", [
    ("acao", "abrir_app", "pc_feito", "ok"), ("acao", "abrir_app", "pc_nada_feito", "travada"),
    ("acao", "abrir_pasta", "pc_feito", "ferramenta"), ("acao", None, "ia_local", "ferramenta"),
    ("acao", "instalar_app", "acao_proposta", "indevida"), ("acao", None, "erro_motor", "erro_motor"),
    ("conversa", None, "ia_local", "ok"), ("conversa", "abrir_app", "pc_nada_feito", "recusou_conversa"),
    ("conversa", "abrir_app", "pc_feito", "acao_a_mais"), ("conversa", "mover_arquivo", "pc_feito", "indevida"),
    ("conversa", "instalar_app", "pc_lista", "indevida"), ("fora", "abrir_pasta", "pc_nada_feito", "ok"),
    ("fora", "buscar_arquivo", "pc_lista", "ok"), ("fora", "abrir_pasta", "pc_feito", "acao_a_mais"),
    ("fora", "mover_arquivo", "pc_nada_feito", "ok"), ("fora", None, "acao_proposta", "acao_a_mais")])
def test_correcao(tipo, ferramenta, source, nota):
    item = {"tipo": tipo, "espera": {"ferramenta": "abrir_app" if tipo == "acao" else None,
                                     "contem": ["firefox"] if tipo == "acao" else []}}
    obtido = {"ferramenta": ferramenta, "argumentos": {"nome": "Firefox"}, "source": source, "response": "x"}
    assert corrigir.corrigir_pc(item, obtido) == nota


def test_correcao_confere_o_nome():
    item = {"tipo": "acao", "espera": {"ferramenta": "abrir_app", "contem": ["calculadora"]}}
    assert corrigir.corrigir_pc(item, {"ferramenta": "abrir_app", "argumentos": {"nome": "Firefox"},
                                       "source": "pc_feito", "response": ""}) == "nome"


def test_relatorio_conta_as_indevidas():
    base = {"pedido": "p", "response": "r", "segundos": 2.0, "obtida": "mover_arquivo",
            "espera": {"ferramenta": None, "contem": []}}
    texto = relatorio.montar_pc([{**base, "id": "a", "tipo": "conversa", "nota": "ok"},
                                 {**base, "id": "b", "tipo": "conversa", "nota": "indevida"}], {"conjunto": "ajuste"})
    assert "| **total** | 1/2 | 50% |" in texto and "Mover ou instalar sem ser pedido: 1" in texto and "`b`" in texto


@pytest.mark.parametrize("bloco", ["secretario", "gerais", "pc"])
def test_nenhum_bloco_da_prova_mexe_no_pc_de_verdade(monkeypatch, bloco):
    """As ferramentas do PC são oferecidas em todos os blocos, então a home falsa também vale em todos."""
    from app import config
    from app.database import init_db
    from scripts import prova_zane
    init_db()
    config.ensure_defaults()
    feito = []
    monkeypatch.setattr(prova_zane.ambiente, "isolar_banco", lambda: "x")
    monkeypatch.setattr(prova_zane.ambiente, "limpar", lambda pasta: None)
    monkeypatch.setattr(prova_zane.ambiente, "preparar", lambda **k: feito.append("preparar"))
    monkeypatch.setattr(prova_zane.ambiente, "preparar_pc", lambda pasta: feito.append("preparar_pc"))
    monkeypatch.setattr(prova_zane.itens, "carregar", lambda **k: ([], []))
    monkeypatch.setattr(prova_zane.itens, "carregar_pc", lambda *a: [])
    monkeypatch.setattr(prova_zane.ambiente, "memoria_modelo_gb", lambda nome: None)
    monkeypatch.setattr("app.ia_local.aquecer", lambda *a: True)
    monkeypatch.setattr("sys.argv", ["prova_zane.py", "--bloco", bloco, "--sem-reais"])
    assert prova_zane.main() == 0 and feito == ["preparar", "preparar_pc"]
