import pytest

from app import erros_motor, i18n, ia_local, orchestrator


@pytest.fixture(autouse=True)
def _banco(banco_temporario):
    pass


def test_alias_ollama_indisponivel_e_a_mesma_classe():
    assert ia_local.OllamaIndisponivel is erros_motor.MotorIndisponivel


def test_classes_reexportadas_por_ia_local():
    for nome in ("ErroMotorIA", "MotorIndisponivel", "ModeloNaoBaixado", "RespostaVazia", "TempoEsgotado", "ChaveInvalida"):
        assert getattr(ia_local, nome) is getattr(erros_motor, nome)
        if nome != "ErroMotorIA":
            assert issubclass(getattr(erros_motor, nome), erros_motor.ErroMotorIA)


def test_mensagem_indisponivel_por_motor():
    erro = erros_motor.MotorIndisponivel()
    assert orchestrator.mensagem_erro_motor(erro, "ollama") == i18n.t("erro_motor_ollama_indisponivel")
    assert orchestrator.mensagem_erro_motor(erro, "openai_compativel") == i18n.t("erro_motor_servidor_indisponivel")
    assert orchestrator.mensagem_erro_motor(erro, "claude") == i18n.t("erro_motor_claude_indisponivel")


def test_mensagem_chave_invalida():
    assert orchestrator.mensagem_erro_motor(erros_motor.ChaveInvalida(), "claude") == i18n.t("erro_motor_chave_invalida")


def test_mensagem_do_ollama_nao_muda():
    # Os outros motores têm texto próprio (ver test_orquestrador_motor.test_mensagem_de_erro_por_motor).
    assert orchestrator.mensagem_erro_motor(erros_motor.ModeloNaoBaixado(), "ollama") == i18n.t("erro_motor_modelo_nao_baixado")
    assert orchestrator.mensagem_erro_motor(erros_motor.TempoEsgotado(), "ollama") == i18n.t("erro_motor_tempo_esgotado")
    assert orchestrator.mensagem_erro_motor(erros_motor.RespostaVazia(), "ollama") == i18n.t("erro_motor_generico")


def test_motor_none_usa_motor_atual(monkeypatch):
    monkeypatch.setattr(orchestrator.motor_ia, "motor_atual", lambda: "claude")
    assert orchestrator.mensagem_erro_motor(erros_motor.MotorIndisponivel()) == i18n.t("erro_motor_claude_indisponivel")
