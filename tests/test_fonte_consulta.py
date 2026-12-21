"""Consulta à fonte escolhida, bloco de contexto e "a resposta usou o trecho?"."""
import pytest

from app import config, fonte_consulta, fonte_online, fonte_zim

PERGUNTA = "Quem escreveu Dom Casmurro?"
TRECHO = {"titulo": "Dom Casmurro", "texto": "Dom Casmurro é um romance de Machado de Assis, publicado em 1899.",
          "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}


@pytest.fixture
def buscadores_vigiados(monkeypatch):
    chamados = []
    monkeypatch.setattr(fonte_online, "buscar", lambda termos, n=2: chamados.append(("online", termos)) or [])
    monkeypatch.setattr(fonte_zim, "buscar", lambda arq, termos, n=2: chamados.append(("offline", termos)) or [])
    return chamados


def test_modelo_nao_consulta(banco_temporario, buscadores_vigiados):
    assert fonte_consulta.consultar(PERGUNTA) == []
    assert buscadores_vigiados == []


def test_offline_usa_o_zim(banco_temporario, zim_teste):
    config.set_setting("fonte_consulta", "wikipedia_offline")
    config.set_setting("fonte_zim_arquivo", zim_teste)
    assert fonte_consulta.consultar(PERGUNTA)[0]["titulo"] == "Dom Casmurro"


def test_offline_com_arquivo_sumido_ou_part(banco_temporario, tmp_path):
    config.set_setting("fonte_consulta", "wikipedia_offline")
    parcial = tmp_path / "wikipedia.zim.part"
    parcial.write_bytes(b"metade")
    for caminho in (str(tmp_path / "sumiu.zim"), str(parcial), ""):
        config.set_setting("fonte_zim_arquivo", caminho)
        assert fonte_consulta.consultar(PERGUNTA) == []


def test_online_sem_aceite_nao_sai_nada(banco_temporario, buscadores_vigiados):
    config.set_setting("fonte_consulta", "wikipedia_online")
    assert fonte_consulta.consultar(PERGUNTA) == []
    assert buscadores_vigiados == []


def test_online_com_aceite_manda_so_os_termos(banco_temporario, buscadores_vigiados):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    fonte_consulta.consultar(PERGUNTA)
    assert buscadores_vigiados == [("online", "escreveu Dom Casmurro")]


def test_pedido_de_secretario_nunca_busca(banco_temporario, buscadores_vigiados):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    assert fonte_consulta.consultar("marca dentista amanhã às 15h") == []
    assert buscadores_vigiados == []


def test_pesquisa_web_ligada_nao_consulta(banco_temporario, buscadores_vigiados):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    config.set_setting("pesquisa_web_ativa", "true")
    assert fonte_consulta.consultar(PERGUNTA) == []
    assert buscadores_vigiados == []


def test_bloco_contexto_vazio_sem_trechos():
    assert fonte_consulta.bloco_contexto([], PERGUNTA) == ""


def test_bloco_contexto_limita_tamanho(banco_temporario):
    longos = [dict(TRECHO, titulo="Primeiro", texto="a" * 2000), dict(TRECHO, titulo="Segundo", texto="b" * 2000)]
    bloco = fonte_consulta.bloco_contexto(longos, PERGUNTA)
    assert "Primeiro" in bloco
    assert bloco.count("a") + bloco.count("b") <= 1500 + 200  # folga para a instrução e os rótulos
    assert "a" * 1400 not in bloco or "b" * 10 not in bloco


def test_bloco_contexto_tem_titulo_e_texto(banco_temporario):
    bloco = fonte_consulta.bloco_contexto([TRECHO], PERGUNTA)
    assert "Dom Casmurro" in bloco and "Machado de Assis" in bloco


def test_fonte_usada():
    assert fonte_consulta.fonte_usada("Foi Machado de Assis.", PERGUNTA, [TRECHO]) == {
        "titulo": "Dom Casmurro", "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}
    assert fonte_consulta.fonte_usada("Não sei.", PERGUNTA, [TRECHO]) is None
    assert fonte_consulta.fonte_usada("Foi José de Alencar.", PERGUNTA, [TRECHO]) is None
    assert fonte_consulta.fonte_usada("Foi Machado de Assis.", PERGUNTA, []) is None


def test_fonte_usada_escolhe_o_trecho_certo():
    outro = dict(TRECHO, titulo="Austrália", texto="A Austrália é um país da Oceania cuja capital é Camberra.",
                 url="/fonte/artigo/Austrália")
    assert fonte_consulta.fonte_usada("A capital é Camberra.", "Qual é a capital da Austrália?",
                                      [TRECHO, outro])["titulo"] == "Austrália"


# Revisão final: a linha só aparece quando a resposta usou mesmo o trecho.
def test_fonte_usada_nao_marca_resposta_generica():
    oi = dict(TRECHO, titulo="Oi (empresa)", texto="A Oi é uma empresa de telecomunicações do Brasil, também presente hoje em vários estados.")
    assert fonte_consulta.fonte_usada("Olá! Como posso ajudar você hoje? Também posso pesquisar.", "oi", [oi]) is None


def test_fonte_usada_nunca_em_nao_sei():
    diabetes = dict(TRECHO, titulo="Diabetes", texto="Diabetes é uma doença que dura muito tempo, durante anos.")
    assert fonte_consulta.fonte_usada("Não sei a resposta, durante muito tempo ninguém soube.", "Quem foi X?", [diabetes]) is None


def test_fonte_usada_com_nome_proprio_basta_um():
    outro = dict(TRECHO, titulo="Austrália", texto="A Austrália é um país da Oceania cuja capital é Camberra.")
    assert fonte_consulta.fonte_usada("Camberra.", "Qual é a capital da Austrália?", [outro])["titulo"] == "Austrália"


# Revisão final: trecho sem relação com a pergunta não entra (nome inventado).
def test_trecho_que_nao_tem_os_nomes_da_pergunta_e_descartado(banco_temporario, monkeypatch):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    tavares = {"titulo": "Tavares", "texto": "Tavares é um município brasileiro do estado da Paraíba.",
               "url": "https://pt.wikipedia.org/wiki/Tavares", "tipo": "online"}
    monkeypatch.setattr(fonte_online, "buscar", lambda termos, n=2: [tavares])
    assert fonte_consulta.consultar("Quem foi Marcos Albuquerque Tavares?") == []


def test_trecho_relevante_continua(banco_temporario, monkeypatch):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    monkeypatch.setattr(fonte_online, "buscar", lambda termos, n=2: [TRECHO])
    assert fonte_consulta.consultar(PERGUNTA) == [TRECHO]


def test_sem_nome_proprio_exige_metade_dos_termos(banco_temporario, monkeypatch):
    config.set_setting("fonte_consulta", "wikipedia_online")
    config.set_setting("fonte_online_aceita", "true")
    foto = dict(TRECHO, titulo="Fotossíntese", texto="Fotossíntese é o processo pelo qual as plantas produzem glicose.")
    longe = dict(TRECHO, titulo="Oxigênio", texto="O oxigênio é um elemento químico.")
    monkeypatch.setattr(fonte_online, "buscar", lambda termos, n=2: [longe, foto])
    assert [t["titulo"] for t in fonte_consulta.consultar("O que é fotossíntese?")] == ["Fotossíntese"]


# Prova offline: 9,6 s por pergunta; o trecho grande deixava o modelo lento.
def test_bloco_contexto_curto(banco_temporario):
    longos = [dict(TRECHO, texto="a " * 1000), dict(TRECHO, titulo="Segundo", texto="b " * 1000)]
    bloco = fonte_consulta.bloco_contexto(longos, PERGUNTA)
    assert bloco.count("a") <= fonte_consulta.LIMITE_TEXTO // 2 + 20 and fonte_consulta.LIMITE_TEXTO <= 600
    assert "Segundo" not in bloco  # só o primeiro trecho


def test_instrucao_fica_no_system_e_nao_no_bloco(banco_temporario):
    """A instrução é fixa: no system ela fica no cache do Ollama e não custa tempo a cada pergunta."""
    from app import orchestrator
    assert "não mencione" in orchestrator.system_chat().lower()
    assert "trecho da wikipédia" in orchestrator.system_chat().lower()
    assert "não mencione" not in fonte_consulta.bloco_contexto([TRECHO], PERGUNTA).lower()


AUSTRALIA = dict(TRECHO, titulo="Austrália", texto=(
    "A Austrália é um país do hemisfério sul. Ocupa a porção continental da Oceania e várias ilhas. "
    "É o sexto maior país do mundo em área. A capital da Austrália é Camberra, e a maior cidade é Sydney. "
    "O país tem cerca de 26 milhões de habitantes."))


def test_bloco_leva_as_frases_com_as_palavras_da_pergunta(banco_temporario):
    bloco = fonte_consulta.bloco_contexto([AUSTRALIA], "Qual é a capital da Austrália?")
    assert "Camberra" in bloco
    assert "sexto maior país" not in bloco


def test_bloco_sem_frase_com_as_palavras_leva_as_primeiras(banco_temporario):
    bloco = fonte_consulta.bloco_contexto([AUSTRALIA], "Quem descobriu esse lugar?")
    assert "hemisfério sul" in bloco and "Oceania" in bloco
    assert "26 milhões" not in bloco


def test_bloco_no_maximo_300_letras_de_texto(banco_temporario):
    longo = dict(TRECHO, texto="Dom Casmurro " + "muito longo " * 100 + ".")
    bloco = fonte_consulta.bloco_contexto([longo], PERGUNTA)
    texto = bloco.split("]\n", 1)[1]
    assert len(texto) <= 301
