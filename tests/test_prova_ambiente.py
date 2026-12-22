from datetime import datetime, timedelta

import pytest

from app import google_agenda, ia_local, memory, motor_claude
from app.erros_motor import MotorIndisponivel
from prova import ambiente, temperatura


@pytest.fixture
def zane(banco_temporario, monkeypatch):
    """Ambiente da prova sobre o banco temporário dos testes, com o Ollama simulado."""
    ambiente.preparar(trocar=monkeypatch.setattr)
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    estado = {"resposta": {"conteudo": "ok", "chamadas": []}}

    def conversar(prompt, system, tools, historico=None):
        r = estado["resposta"]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(ia_local, "conversar", conversar)
    return estado


def test_eventos_falsos_relativos():
    sexta = datetime(2026, 12, 18, 9, 0).astimezone()
    eventos = {e["titulo"]: e for e in ambiente.eventos_falsos(sexta)}
    reuniao = eventos["Reunião com o João"]["inicio"]
    assert reuniao.date() == datetime(2026, 12, 25).date() and reuniao.hour == 10
    assert eventos["Dentista"]["inicio"].date() == (sexta + timedelta(days=1)).date()
    assert eventos["Dentista"]["inicio"].hour == 15
    assert eventos["Academia"]["inicio"].hour == 7
    assert eventos["Aniversário da Ana"]["dia_inteiro"] is True


def test_preparar_desliga_memoria_e_protege_agenda_real(zane):
    assert memory.recall("qualquer coisa") == []
    with pytest.raises(AssertionError):
        google_agenda.criar_evento({})
    with pytest.raises(AssertionError):
        google_agenda.apagar_evento("x")


def test_executar_captura_acao_de_evento(zane):
    amanha = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=15, minute=0, second=0, microsecond=0)
    zane["resposta"] = {"conteudo": "", "chamadas": [
        {"nome": "criar_evento", "argumentos": {"titulo": "Dentista", "inicio": amanha.isoformat()}}]}
    obtido = ambiente.executar("marca dentista amanhã às 15h")
    assert obtido["source"] == "acao_proposta"
    assert obtido["acao_tipo"] == "criar_evento"
    assert obtido["acao_dados"]["titulo"] == "Dentista"
    assert obtido["segundos"] >= 0


def test_executar_desmarcar_usa_agenda_falsa(zane):
    obtido = ambiente.executar("desmarca o dentista")
    assert obtido["acao_tipo"] == "desmarcar_evento"
    assert "Dentista" in obtido["acao_dados"]["titulo"]


def test_executar_sem_acao(zane):
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["acao_tipo"] is None and obtido["acao_dados"] is None
    assert obtido["response"] == "ok"


def test_motor_parado_vira_erro_motor(zane):
    zane["resposta"] = MotorIndisponivel("parado")
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["source"] == "erro_motor"


def test_temperatura_sem_sensor_devolve_none(tmp_path):
    assert temperatura.ler(pasta=str(tmp_path)) is None


def test_temperatura_le_zona_da_cpu(tmp_path):
    for nome, tipo, valor in [("thermal_zone0", "acpitz", "90000"), ("thermal_zone1", "x86_pkg_temp", "62000")]:
        zona = tmp_path / nome
        zona.mkdir()
        (zona / "type").write_text(tipo + "\n")
        (zona / "temp").write_text(valor + "\n")
    assert temperatura.ler(pasta=str(tmp_path)) == 62.0


# Frases naturais que o Zane de hoje não reconhece como pergunta de agenda (vão para o
# modelo, que não lê a agenda). Ficam na prova porque são falhas reais do app.
LACUNAS_DO_APP = ["age-011", "age-014", "age-016", "age-018"]


@pytest.mark.parametrize("dias", range(7))
def test_itens_de_agenda_passam_em_qualquer_dia_da_semana(banco_temporario, monkeypatch, dias):
    """As perguntas de agenda são respondidas por código: precisam acertar todo dia, com qualquer modelo."""
    from app import agenda_do_dia
    from prova import corrigir, itens
    agora = (datetime(2026, 12, 14, 9, 0) + timedelta(days=dias)).astimezone()
    monkeypatch.setattr(ambiente, "_agora", lambda: agora)
    monkeypatch.setattr(google_agenda, "listar_eventos", ambiente._listar_eventos)
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    _, secretario = itens.carregar()
    falhas = []
    for item in [i for i in secretario if i["tipo"] == "agenda"]:
        resposta = agenda_do_dia.responder(item["pedido"], agora)
        obtido = {"source": "agenda" if resposta else "llm", "response": resposta or "",
                  "acao_tipo": None, "acao_dados": None}
        ok, motivo = corrigir.corrigir_secretario(item, obtido, agora.date())
        if not ok:
            falhas.append(f"{item['id']} {motivo}")
    assert falhas == [f"{id_} source" for id_ in LACUNAS_DO_APP]


def test_erro_inesperado_num_item_nao_derruba_a_prova(zane, monkeypatch):
    from app import orchestrator
    monkeypatch.setattr(orchestrator, "handle_command", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("travou")))
    obtido = ambiente.executar("qualquer coisa")
    assert obtido["source"] == "erro_prova"
    assert "travou" in obtido["response"]
    assert obtido["acao_tipo"] is None


def test_limpar_apaga_a_pasta_temporaria(tmp_path):
    pasta = tmp_path / "zane-prova-x"
    (pasta / "memory").mkdir(parents=True)
    (pasta / "zane.db").write_text("pedidos reais")
    ambiente.limpar(str(pasta))
    assert not pasta.exists()


def test_monitor_pausa_so_depois_de_um_minuto_acima():
    m = temperatura.Monitor(limite=80.0, tolerancia_s=60)
    m.registrar(85, 0)
    m.registrar(85, 50)
    assert not m.quente
    m.registrar(85, 61)
    assert m.quente
    m.registrar(79, 70)
    assert not m.quente


def test_monitor_pico_entre_leituras_zera_a_contagem():
    m = temperatura.Monitor(limite=80.0, tolerancia_s=60)
    m.registrar(85, 0)
    m.registrar(70, 30)
    m.registrar(85, 40)
    m.registrar(85, 90)
    assert not m.quente


def test_monitor_esperar_conta_o_tempo_parado():
    m = temperatura.Monitor(intervalo_s=5)
    m.quente = True
    dormidos = []

    def dormir(s):
        dormidos.append(s)
        if len(dormidos) == 3:
            m.quente = False

    assert m.esperar(dormir=dormir) == 15
    assert m.esperar(dormir=dormir) == 0


def test_monitor_em_segundo_plano_le_o_sensor():
    import time as t
    leituras = []
    m = temperatura.Monitor(ler=lambda: leituras.append(1) or 50.0, intervalo_s=0.01)
    m.iniciar()
    t.sleep(0.1)
    m.parar()
    assert len(leituras) >= 2 and not m.quente


def test_preparar_padrao_fica_so_no_modelo(zane):
    from app import config
    assert config.get_setting("fonte_consulta") == "modelo"


def test_preparar_com_fonte_online(banco_temporario, monkeypatch):
    from app import config
    ambiente.preparar(trocar=monkeypatch.setattr, fonte="online")
    assert config.get_setting("fonte_consulta") == "wikipedia_online"
    assert config.get_setting("fonte_online_aceita") == "true"


def test_preparar_com_fonte_offline(banco_temporario, monkeypatch, zim_teste):
    from app import config
    ambiente.preparar(trocar=monkeypatch.setattr, fonte="offline", zim=zim_teste)
    assert config.get_setting("fonte_consulta") == "wikipedia_offline"
    assert config.get_setting("fonte_zim_arquivo") == zim_teste


def test_preparar_offline_sem_zim_falha(banco_temporario, monkeypatch):
    with pytest.raises(ValueError):
        ambiente.preparar(trocar=monkeypatch.setattr, fonte="offline")


def test_executar_repassa_a_fonte(zane, monkeypatch):
    from app import fonte_consulta
    trecho = {"titulo": "Dom Casmurro", "texto": "Dom Casmurro é um romance de Machado de Assis.",
              "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}
    monkeypatch.setattr(fonte_consulta, "consultar", lambda texto: [trecho])
    zane["resposta"] = {"conteudo": "Foi Machado de Assis.", "chamadas": []}
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["fonte"]["titulo"] == "Dom Casmurro"


def test_executar_conta_artigos_encontrados(zane, monkeypatch):
    """Revisão final: a prova mede quantas perguntas tiveram artigo, não só a linha mostrada."""
    from app import fonte_consulta
    trecho = {"titulo": "Dom Casmurro", "texto": "Romance.", "url": "/fonte/artigo/Dom_Casmurro", "tipo": "offline"}
    monkeypatch.setattr(fonte_consulta, "consultar", lambda texto: [trecho])
    ambiente.preparar(trocar=monkeypatch.setattr)  # embrulha consultar para contar
    zane["resposta"] = {"conteudo": "Não sei.", "chamadas": []}
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["artigos"] == 1 and obtido["fonte"] is None


class _RespostaPs:
    def __init__(self, corpo):
        self._corpo = corpo

    def json(self):
        return self._corpo


def test_memoria_do_modelo_carregado(monkeypatch):
    corpo = {"models": [{"name": "outro:1b", "size": 1}, {"name": "qwen2.5:3b", "size": 2_168_360_795}]}
    monkeypatch.setattr(ambiente.requests, "get", lambda *a, **k: _RespostaPs(corpo))
    assert round(ambiente.memoria_modelo_gb("qwen2.5:3b"), 2) == 2.17
    assert ambiente.memoria_modelo_gb("nao-carregado:4b") is None


def test_memoria_com_ollama_parado_nao_derruba_a_prova(monkeypatch):
    def recusa(*a, **k):
        raise ambiente.requests.ConnectionError("parado")
    monkeypatch.setattr(ambiente.requests, "get", recusa)
    assert ambiente.memoria_modelo_gb("qwen2.5:3b") is None
