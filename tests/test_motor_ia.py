"""
Testes da escolha do motor de IA (configuração motor_ia e app/motor_ia.py).
"""
import pytest

from app import config, database, external_ai, i18n, ia_local, motor_ia
from app.relogio import agora_utc


def _banco_novo(tmp_path, monkeypatch, settings_antigas=None):
    """Banco vazio, opcionalmente com configurações de uma instalação anterior."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "zane.db"))
    database.init_db()
    if settings_antigas:
        with database.get_connection() as conn:
            for chave, valor in settings_antigas.items():
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (chave, valor, agora_utc().isoformat()),
                )
            conn.commit()
    config.ensure_defaults()


# ---------- configuração ----------

def test_padrao_de_instalacao_nova_e_ollama(banco_temporario):
    assert config.get_setting("motor_ia") == "ollama"
    assert config.get_setting("modelo_ollama") == "qwen2.5:3b"


def test_instalacao_antiga_com_chave_anthropic_fica_no_claude(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane"})
    assert config.get_setting("motor_ia") == "claude"


def test_instalacao_antiga_sem_chave_vai_para_ollama(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane"})
    assert config.get_setting("motor_ia") == "ollama"


def test_instalacao_nova_com_chave_no_env_vai_para_ollama(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    _banco_novo(tmp_path, monkeypatch)
    assert config.get_setting("motor_ia") == "ollama"


def test_migracao_nao_mexe_em_motor_ja_escolhido(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane", "motor_ia": "ollama"})
    assert config.get_setting("motor_ia") == "ollama"


def test_set_motor_normaliza_maiusculas_e_espacos(banco_temporario):
    assert config.set_setting("motor_ia", " Claude ")["value"] == "claude"
    assert config.get_setting("motor_ia") == "claude"


def test_set_motor_invalido_levanta_value_error(banco_temporario):
    with pytest.raises(ValueError) as erro:
        config.set_setting("motor_ia", "gpt")
    assert "ollama" in str(erro.value) and "claude" in str(erro.value)
    assert config.get_setting("motor_ia") == "ollama"


# ---------- seletor ----------

def _claude_proibido(monkeypatch):
    def nao_chame(*a, **k):
        raise AssertionError("o Claude não pode ser chamado com motor_ia=ollama")

    monkeypatch.setattr(external_ai, "ask_external_ai", nao_chame)


def test_motor_atual_le_a_configuracao(banco_temporario):
    assert motor_ia.motor_atual() == "ollama"
    config.set_setting("motor_ia", "claude")
    assert motor_ia.motor_atual() == "claude"


def test_perguntar_com_ollama_nao_toca_no_claude(banco_temporario, monkeypatch):
    _claude_proibido(monkeypatch)
    recebido = {}

    def fake_local(prompt, system):
        recebido.update(prompt=prompt, system=system)
        return "resposta local"

    monkeypatch.setattr(ia_local, "perguntar", fake_local)

    assert motor_ia.perguntar("P", context="C") == "resposta local"
    assert recebido["prompt"] == (
        f"{i18n.t('external_ai_contexto_label')}:\nC\n\n{i18n.t('external_ai_tarefa_label')}:\nP"
    )
    assert recebido["system"] == i18n.t("external_ai_system_padrao")


def test_perguntar_sem_contexto_manda_o_prompt_puro(banco_temporario, monkeypatch):
    recebido = {}
    monkeypatch.setattr(ia_local, "perguntar", lambda prompt, system: recebido.update(prompt=prompt, system=system) or "ok")
    motor_ia.perguntar("P", system="S")
    assert recebido == {"prompt": "P", "system": "S"}


def test_perguntar_com_claude_usa_external_ai(banco_temporario, monkeypatch):
    config.set_setting("motor_ia", "claude")
    recebido = {}

    def fake_claude(prompt, system=None, context=""):
        recebido.update(prompt=prompt, system=system, context=context)
        return "resposta do claude"

    monkeypatch.setattr(external_ai, "ask_external_ai", fake_claude)
    monkeypatch.setattr(ia_local, "perguntar", lambda *a, **k: pytest.fail("o Ollama não deveria ser chamado"))

    assert motor_ia.perguntar("P", system="S") == "resposta do claude"
    assert recebido == {"prompt": "P", "system": "S", "context": ""}


def test_erro_do_ollama_propaga_sem_cair_no_claude(banco_temporario, monkeypatch):
    _claude_proibido(monkeypatch)

    def ollama_fora(prompt, system):
        raise ia_local.OllamaIndisponivel("recusada")

    monkeypatch.setattr(ia_local, "perguntar", ollama_fora)
    with pytest.raises(ia_local.OllamaIndisponivel):
        motor_ia.perguntar("P")
