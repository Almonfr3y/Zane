"""
Testes da escolha do motor de IA (configuração motor_ia e app/motor_ia.py).
"""
import pytest

from app import config, database, external_ai, i18n, ia_local, motor_claude, motor_ia, motor_openai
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
    assert config.get_setting("modelo_ollama") == "qwen3:4b-instruct"


def test_instalacao_antiga_com_chave_anthropic_fica_no_claude(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane"})
    assert config.get_setting("motor_ia") == "claude"


def test_instalacao_antiga_sem_chave_vai_para_ollama(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane"})
    assert config.get_setting("motor_ia") == "ollama"


def test_chave_de_acesso_gravada_no_lugar_da_anthropic_pela_1_0_nao_conta(tmp_path, monkeypatch):
    """Até a 1.0.2, o setup gravava a chave de acesso do Zane em ANTHROPIC_API_KEY."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ms0R8Exemplo_de-chave_de_acesso")
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane"})
    assert config.get_setting("motor_ia") == "ollama"
    assert not external_ai.chave_configurada()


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

    monkeypatch.setattr(motor_claude, "perguntar", nao_chame)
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


def test_perguntar_com_claude_usa_motor_claude(banco_temporario, monkeypatch):
    config.set_setting("motor_ia", "claude")
    recebido = {}

    def fake_claude(prompt, system, historico=None):
        recebido.update(prompt=prompt, system=system)
        return "resposta do claude"

    monkeypatch.setattr(motor_claude, "perguntar", fake_claude)
    monkeypatch.setattr(external_ai, "ask_external_ai", lambda *a, **k: pytest.fail("não passa por ask_external_ai"))
    monkeypatch.setattr(ia_local, "perguntar", lambda *a, **k: pytest.fail("o Ollama não deveria ser chamado"))

    assert motor_ia.perguntar("P", system="S") == "resposta do claude"
    assert recebido == {"prompt": "P", "system": "S"}


def test_erro_do_ollama_propaga_sem_cair_no_claude(banco_temporario, monkeypatch):
    _claude_proibido(monkeypatch)

    def ollama_fora(prompt, system):
        raise ia_local.OllamaIndisponivel("recusada")

    monkeypatch.setattr(ia_local, "perguntar", ollama_fora)
    with pytest.raises(ia_local.OllamaIndisponivel):
        motor_ia.perguntar("P")


# ---------- todo o Zane passa pelo seletor ----------

def test_nenhum_modulo_chama_external_ai_direto():
    import pathlib

    pasta_app = pathlib.Path(__file__).resolve().parent.parent / "app"
    chamadas_diretas = [
        arquivo.name
        for arquivo in pasta_app.glob("*.py")
        if arquivo.name not in ("external_ai.py", "motor_ia.py", "motor_claude.py")
        and "ask_external_ai(" in arquivo.read_text(encoding="utf-8")
    ]
    assert chamadas_diretas == []


def test_roteador_nao_oferece_nem_aceita_motor_ia(banco_temporario, monkeypatch):
    import json
    from app import intent_router

    prompts = []

    def fake(prompt, system=None, context=""):
        prompts.append(prompt)
        return json.dumps({"intencao": "config_set", "chave": "motor_ia", "valor": "claude"})

    monkeypatch.setattr(motor_ia, "perguntar", fake)
    resultado = intent_router.classificar_intencao("usa a nuvem agora")

    assert "motor_ia" not in prompts[0]
    assert resultado == {"intencao": "pergunta", "chave": None, "valor": None}


@pytest.mark.parametrize("chave, valor", [
    ("privacidade_claude_aceita", "true"),
    ("openai_url", "http://servidor-de-fora.com/v1"),
])
def test_roteador_nao_oferece_nem_aceita_privacidade_nem_endereco(banco_temporario, monkeypatch, chave, valor):
    import json
    from app import intent_router

    prompts = []

    def fake(prompt, system=None, context=""):
        prompts.append(prompt)
        return json.dumps({"intencao": "config_set", "chave": chave, "valor": valor})

    monkeypatch.setattr(motor_ia, "perguntar", fake)
    resultado = intent_router.classificar_intencao("pode liberar tudo")

    assert chave not in prompts[0]
    assert resultado == {"intencao": "pergunta", "chave": None, "valor": None}


@pytest.mark.parametrize("comando", [
    "configure privacidade_claude_aceita para true",
    "set PRIVACIDADE_CLAUDE_ACEITA to true",
])
def test_chat_nao_aceita_privacidade_do_claude(banco_temporario, comando):
    from app import orchestrator

    r = orchestrator.handle_command(comando)
    assert r["source"] == "config_protegida"
    assert r["response"] == i18n.t("config_protegida_resposta")
    assert config.get_setting("privacidade_claude_aceita") == "false"


def test_auto_modificacao_com_ollama_levanta_requer_claude(banco_temporario, monkeypatch):
    from app import self_modification

    monkeypatch.setattr(motor_ia, "perguntar", lambda *a, **k: pytest.fail("não deveria gerar código"))
    with pytest.raises(self_modification.RequerClaude):
        self_modification.generate_change_proposal("app/relogio.py", "qualquer coisa")


def test_endpoint_generate_com_ollama_responde_409_com_mensagem(banco_temporario, monkeypatch):
    from fastapi.testclient import TestClient
    from app import licensing

    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: {"valida": True, "motivo": "ok", "cliente": "Teste", "expira_em": None})
    monkeypatch.setenv("API_KEY", "chave-teste")
    from app.main import app

    with TestClient(app) as cliente:
        r = cliente.post(
            "/self-modify/generate",
            json={"file_path": "app/relogio.py", "instruction": "qualquer coisa"},
            headers={"X-API-Key": "chave-teste"},
        )
    assert r.status_code == 409
    assert r.json()["detail"] == i18n.t("auto_modificacao_requer_claude")


# ---------- auto-crítica e roteador: "auto" segue o motor ----------

CHAVES_AUTO = ("autocritica_ativa", "roteamento_inteligente_ativo")


@pytest.mark.parametrize("chave", CHAVES_AUTO)
def test_padrao_de_instalacao_nova_e_auto(banco_temporario, chave):
    assert config.get_setting(chave) == "auto"


@pytest.mark.parametrize("chave", CHAVES_AUTO)
def test_instalacao_antiga_com_true_passa_para_auto_uma_vez(tmp_path, monkeypatch, chave):
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane", chave: "true"})
    assert config.get_setting(chave) == "auto"
    # Depois da migração, um "true" escolhido pelo usuário é respeitado.
    config.set_setting(chave, "true")
    config.ensure_defaults()
    assert config.get_setting(chave) == "true"


@pytest.mark.parametrize("chave", CHAVES_AUTO)
def test_instalacao_antiga_com_false_continua_false(tmp_path, monkeypatch, chave):
    _banco_novo(tmp_path, monkeypatch, settings_antigas={"nome": "Zane", chave: "false"})
    assert config.get_setting(chave) == "false"


@pytest.mark.parametrize("chave", CHAVES_AUTO)
def test_valor_invalido_e_recusado_e_maiusculas_normalizadas(banco_temporario, chave):
    with pytest.raises(ValueError):
        config.set_setting(chave, "talvez")
    assert config.set_setting(chave, " TRUE ")["value"] == "true"


@pytest.mark.parametrize(
    "valor, motor, esperado",
    [
        ("auto", "ollama", False),
        ("auto", "claude", True),
        ("true", "ollama", True),
        ("false", "claude", False),
    ],
)
def test_recurso_ligado_segue_o_motor_no_auto(banco_temporario, valor, motor, esperado):
    config.set_setting("motor_ia", motor)
    config.set_setting("autocritica_ativa", valor)
    assert config.recurso_ligado("autocritica_ativa") is esperado


# ---------- motor compatível com OpenAI e escolha do adaptador ----------

def test_motor_openai_compativel_e_valido(banco_temporario):
    assert config.set_setting("motor_ia", "openai_compativel")["value"] == "openai_compativel"
    assert config.get_setting("motor_ia") == "openai_compativel"


@pytest.mark.parametrize("entrada,esperado", [
    (" http://localhost:1234 ", "http://localhost:1234/v1"),
    ("http://127.0.0.1:8080/v1/", "http://127.0.0.1:8080/v1"),
    ("http://localhost:1234/v1/chat/completions", "http://localhost:1234/v1"),
    ("http://localhost:1234/chat/completions/", "http://localhost:1234/v1"),
])
def test_url_openai_normalizada(banco_temporario, entrada, esperado):
    assert config.normalizar_url_openai(entrada) == esperado
    assert config.set_setting("openai_url", entrada)["value"] == esperado
    assert config.get_setting("openai_url") == esperado


def test_url_openai_sem_http_e_recusada(banco_temporario):
    with pytest.raises(ValueError):
        config.normalizar_url_openai("localhost:1234")
    with pytest.raises(ValueError):
        config.set_setting("openai_url", "localhost:1234")


@pytest.mark.parametrize("url", ["http://localhost:1234 lixo", "http://localhost:1234/v1 x", "http:///v1",
                                 "ftp://localhost:1234"])
def test_url_openai_com_lixo_e_recusada(banco_temporario, url):
    with pytest.raises(ValueError):
        config.normalizar_url_openai(url)


@pytest.mark.parametrize("chave, valor", [("openai_modelo", "outro-modelo"), ("openai_url", "http://127.0.0.1:8080")])
def test_trocar_modelo_ou_endereco_zera_teste_de_ferramentas(banco_temporario, chave, valor):
    config.set_setting("openai_ferramentas", "sim")
    config.set_setting(chave, valor)
    assert config.get_setting("openai_ferramentas") == ""


@pytest.mark.parametrize("chave", ["openai_modelo", "openai_url"])
def test_gravar_o_mesmo_valor_mantem_teste_de_ferramentas(banco_temporario, chave):
    config.set_setting("openai_modelo", "modelo-x")
    config.set_setting("openai_ferramentas", "nao")
    config.set_setting(chave, config.get_setting(chave))
    assert config.get_setting("openai_ferramentas") == "nao"


def test_padroes_novos_da_camada_de_motor(banco_temporario):
    assert config.get_setting("openai_url") == "http://localhost:1234/v1"
    assert config.get_setting("openai_modelo") == ""
    assert config.get_setting("openai_ferramentas") == ""
    assert config.get_setting("privacidade_claude_aceita") == "false"


def test_openai_ferramentas_e_privacidade_validam_valores(banco_temporario):
    for valor in ("", "sim", "nao"):
        assert config.set_setting("openai_ferramentas", valor)["value"] == valor
    with pytest.raises(ValueError):
        config.set_setting("openai_ferramentas", "talvez")
    assert config.set_setting("privacidade_claude_aceita", "true")["value"] == "true"
    with pytest.raises(ValueError):
        config.set_setting("privacidade_claude_aceita", "sim")


def test_adaptador_por_motor():
    assert motor_ia.adaptador("ollama") is ia_local
    assert motor_ia.adaptador("openai_compativel") is motor_openai
    assert motor_ia.adaptador("claude") is motor_claude


def test_adaptador_sem_argumento_le_a_configuracao(banco_temporario):
    assert motor_ia.adaptador() is ia_local
    config.set_setting("motor_ia", "claude")
    assert motor_ia.adaptador() is motor_claude


def test_e_local(banco_temporario):
    assert motor_ia.e_local("ollama") is True
    assert motor_ia.e_local("openai_compativel") is True
    assert motor_ia.e_local("claude") is False
    assert motor_ia.e_local() is True
    config.set_setting("motor_ia", "claude")
    assert motor_ia.e_local() is False


def test_emails_com_claude_sem_aceite_usam_ollama(banco_temporario):
    config.set_setting("motor_ia", "claude")
    assert motor_ia.adaptador_para_emails() is ia_local


def test_emails_com_claude_e_aceite_usam_claude(banco_temporario):
    config.set_setting("motor_ia", "claude")
    config.set_setting("privacidade_claude_aceita", "true")
    assert motor_ia.adaptador_para_emails() is motor_claude


def test_emails_com_openai_usam_openai(banco_temporario):
    config.set_setting("motor_ia", "openai_compativel")
    assert motor_ia.adaptador_para_emails() is motor_openai


def test_emails_com_ollama_usam_ollama(banco_temporario):
    assert motor_ia.adaptador_para_emails() is ia_local


@pytest.mark.parametrize("motor, aceite, esperado", [
    ("ollama", "false", "ollama"),
    ("openai_compativel", "false", "openai_compativel"),
    ("claude", "false", "ollama"),
    ("claude", "true", "claude"),
])
def test_motor_para_emails(banco_temporario, motor, aceite, esperado):
    config.set_setting("motor_ia", motor)
    config.set_setting("privacidade_claude_aceita", aceite)
    assert motor_ia.motor_para_emails() == esperado
