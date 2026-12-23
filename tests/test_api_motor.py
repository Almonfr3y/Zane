"""
Testes da API ligada ao motor de IA: primeira abertura, estado do Ollama,
download do modelo, troca da chave da Anthropic e diagnóstico.
"""
import pytest
from fastapi.testclient import TestClient

from app import config, ia_local, licensing, motor_claude, motor_openai, rate_limit
from app.erros_motor import MotorIndisponivel

CHAVE_LOCAL = "chave-local-teste"
HEADERS = {"X-API-Key": CHAVE_LOCAL}


def _status(rodando=True, baixado=True):
    return {
        "rodando": rodando,
        "modelo": "qwen3:4b-instruct",
        "modelo_baixado": baixado,
        "versao": "0.5.0" if rodando else None,
        "download": {"ativo": False, "baixado": 0, "total": 0, "erro": None},
    }


@pytest.fixture
def cliente(banco_temporario, monkeypatch, tmp_path):
    monkeypatch.setattr(
        licensing,
        "verificar_licenca_do_ambiente",
        lambda: {"valida": True, "motivo": "ok", "cliente": "Teste", "expira_em": None},
    )
    monkeypatch.setenv("API_KEY", CHAVE_LOCAL)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(ia_local, "status", lambda: _status())
    from app import main

    monkeypatch.setattr(main, "ENV_PATH", str(tmp_path / ".env"))
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


# ---------- /setup-info ----------

def test_setup_info_ollama_pronto(cliente):
    info = cliente.get("/setup-info").json()
    assert info["motor_ia"] == "ollama"
    assert info["motor_pronto"] is True
    assert info["primeiro_start"] is False
    assert info["ollama"] == _status()
    assert info["anthropic_configurada"] is False


def test_setup_info_ollama_fora_do_ar(cliente, monkeypatch):
    monkeypatch.setattr(ia_local, "status", lambda: _status(rodando=False, baixado=False))
    info = cliente.get("/setup-info").json()
    assert info["motor_pronto"] is False
    assert info["primeiro_start"] is True


def test_setup_info_ollama_sem_modelo_nao_esta_pronto(cliente, monkeypatch):
    monkeypatch.setattr(ia_local, "status", lambda: _status(baixado=False))
    assert cliente.get("/setup-info").json()["motor_pronto"] is False


def test_setup_info_claude_com_chave_esta_pronto(cliente, monkeypatch):
    config.set_setting("motor_ia", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-segredo")
    monkeypatch.setattr(ia_local, "status", lambda: _status(rodando=False, baixado=False))
    info = cliente.get("/setup-info").json()
    assert info["motor_pronto"] is True
    assert info["anthropic_configurada"] is True


def test_setup_info_claude_sem_chave_nao_esta_pronto(cliente):
    config.set_setting("motor_ia", "claude")
    assert cliente.get("/setup-info").json()["motor_pronto"] is False


def test_setup_info_nao_expoe_a_chave_anthropic(cliente, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-segredo")
    assert "sk-segredo" not in cliente.get("/setup-info").text


# ---------- /ollama/* ----------

def test_ollama_status_exige_api_key(cliente):
    assert cliente.get("/ollama/status").status_code == 401


def test_ollama_status_devolve_o_status(cliente):
    r = cliente.get("/ollama/status", headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == _status()


def test_ollama_status_fica_fora_do_limite_de_requisicoes(cliente, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    respostas = [cliente.get("/ollama/status", headers=HEADERS).status_code for _ in range(5)]
    assert respostas == [200] * 5
    # e o limite continua valendo para as outras rotas
    outras = [cliente.get("/settings", headers=HEADERS).status_code for _ in range(3)]
    assert outras[-1] == 429


def test_baixar_modelo_exige_api_key(cliente):
    assert cliente.post("/ollama/baixar-modelo").status_code == 401


def test_baixar_modelo_dispara_download(cliente, monkeypatch):
    chamadas = []
    monkeypatch.setattr(ia_local, "baixar_modelo", lambda: chamadas.append(1) or {"iniciado": True})
    r = cliente.post("/ollama/baixar-modelo", headers=HEADERS)
    assert r.json() == {"iniciado": True}
    assert chamadas == [1]


# ---------- /setup (chave da Anthropic) ----------

def test_primeira_chave_entra_sem_api_key(cliente, tmp_path):
    r = cliente.post("/setup", json={"anthropic_api_key": "sk-primeira"})
    assert r.json() == {"status": "ok"}
    assert "ANTHROPIC_API_KEY=sk-primeira" in (tmp_path / ".env").read_text()


def test_trocar_chave_existente_sem_api_key_da_401(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-antiga")
    r = cliente.post("/setup", json={"anthropic_api_key": "sk-nova"})
    assert r.status_code == 401
    assert not (tmp_path / ".env").exists() or "sk-nova" not in (tmp_path / ".env").read_text()


def test_trocar_chave_existente_com_api_key_grava(cliente, monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("API_KEY=x\nANTHROPIC_API_KEY=sk-antiga\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-antiga")
    r = cliente.post("/setup", json={"anthropic_api_key": "sk-nova"}, headers=HEADERS)
    assert r.json() == {"status": "ok"}
    conteudo = (tmp_path / ".env").read_text()
    assert "ANTHROPIC_API_KEY=sk-nova" in conteudo
    assert "sk-antiga" not in conteudo


def test_chave_invalida_e_recusada(cliente):
    assert cliente.post("/setup", json={"anthropic_api_key": "abc"}).status_code == 400


# ---------- /diagnostics ----------

def test_diagnostics_inclui_ollama(cliente):
    r = cliente.get("/diagnostics", headers=HEADERS)
    assert r.json()["ollama"] == _status()


# ---------- correções da revisão final ----------

def test_primeira_abertura_grava_api_key_sem_tocar_na_anthropic(banco_temporario, monkeypatch, tmp_path):
    """Com o .env copiado do .env.example, a chave de acesso gerada vai para API_KEY, não para ANTHROPIC_API_KEY."""
    import pathlib
    from app import main

    exemplo = pathlib.Path(__file__).resolve().parent.parent / ".env.example"
    env = tmp_path / ".env"
    env.write_text(exemplo.read_text())
    monkeypatch.setattr(main, "ENV_PATH", str(env))
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", lambda: {"valida": True, "motivo": "ok", "cliente": "T", "expira_em": None})

    main.startup()

    linhas = env.read_text().splitlines()
    assert "ANTHROPIC_API_KEY=" in linhas
    assert any(l.startswith("API_KEY=") and len(l) > len("API_KEY=") for l in linhas)


def test_setup_recusa_chave_com_quebra_de_linha(cliente, tmp_path):
    r = cliente.post("/setup", json={"anthropic_api_key": "sk-x\nOLLAMA_URL=http://fora.example:11434"})
    assert r.status_code == 400
    env = tmp_path / ".env"
    assert not env.exists() or "OLLAMA_URL" not in env.read_text()


def test_research_com_ollama_fora_responde_503_com_mensagem(cliente, monkeypatch):
    from app import i18n, web_research

    def falha(*a, **k):
        raise ia_local.OllamaIndisponivel("recusada")

    monkeypatch.setattr(web_research, "pesquisar_e_concluir", falha)
    r = cliente.post("/research", json={"text": "algo"}, headers=HEADERS)
    assert r.status_code == 503
    assert r.json()["detail"] == i18n.t("erro_motor_ollama_indisponivel")


# ---------- aquecimento do modelo pelo painel ----------

def _contar_aquecimentos(monkeypatch):
    from app import orchestrator
    chamadas = []
    monkeypatch.setattr(orchestrator, "aquecer_motor_em_segundo_plano", lambda: chamadas.append(1))
    return chamadas


@pytest.mark.parametrize("chave,valor", [("motor_ia", "ollama"), ("modelo_ollama", "qwen2.5:1.5b")])
def test_salvar_motor_ou_modelo_no_painel_aquece(cliente, monkeypatch, chave, valor):
    chamadas = _contar_aquecimentos(monkeypatch)
    r = cliente.post("/settings", json={"key": chave, "value": valor}, headers=HEADERS)
    assert r.status_code == 200
    assert chamadas == [1]


def test_salvar_outra_configuracao_nao_aquece(cliente, monkeypatch):
    chamadas = _contar_aquecimentos(monkeypatch)
    cliente.post("/settings", json={"key": "cache_ttl_minutos", "value": "30"}, headers=HEADERS)
    assert chamadas == []


def test_valor_invalido_de_manter_carregado_responde_400(cliente):
    r = cliente.post("/settings", json={"key": "ollama_manter_carregado_min", "value": "muito"}, headers=HEADERS)
    assert r.status_code == 400


def test_boot_do_backend_aquece(banco_temporario, monkeypatch):
    from app import main, orchestrator
    chamadas = []
    monkeypatch.setattr(orchestrator, "aquecer_motor_em_segundo_plano", lambda: chamadas.append(1))
    monkeypatch.setenv("API_KEY", CHAVE_LOCAL)
    with TestClient(main.app):
        pass
    assert chamadas == [1]


# ---------- estado, modelos e teste do servidor ----------

def test_setup_info_pronto_com_openai(cliente, monkeypatch):
    config.set_setting("motor_ia", "openai_compativel")
    monkeypatch.setattr(ia_local, "status", lambda: _status(rodando=False, baixado=False))
    monkeypatch.setattr(motor_openai, "estado", lambda: {"pronto": True, "rodando": True, "modelo": "m", "ferramentas": ""})
    info = cliente.get("/setup-info").json()
    assert info["motor_ia"] == "openai_compativel"
    assert info["motor_pronto"] is True
    assert info["primeiro_start"] is False
    assert info["ollama"] == _status(rodando=False, baixado=False)


def test_modelos_por_motor(cliente, monkeypatch):
    monkeypatch.setattr(ia_local, "listar_modelos", lambda: ["qwen2.5:3b", "llama3.2:3b"])
    monkeypatch.setattr(motor_openai, "listar_modelos", lambda: ["modelo-a"])
    monkeypatch.setattr(motor_claude, "listar_modelos", lambda: ["claude-opus-5-5"])
    assert cliente.get("/motor/modelos", headers=HEADERS).json() == {"modelos": ["qwen2.5:3b", "llama3.2:3b"]}
    r = cliente.get("/motor/modelos?motor=openai_compativel", headers=HEADERS)
    assert r.json() == {"modelos": ["modelo-a"]}
    r = cliente.get("/motor/modelos?motor=claude", headers=HEADERS)
    assert r.json() == {"modelos": ["claude-opus-5-5"]}
    r = cliente.get("/motor/modelos?motor=inexistente", headers=HEADERS)
    assert r.status_code == 422


def test_modelos_com_servidor_fora_devolve_lista_vazia(cliente, monkeypatch):
    def fora():
        raise MotorIndisponivel("fora")
    monkeypatch.setattr(motor_openai, "listar_modelos", fora)
    r = cliente.get("/motor/modelos?motor=openai_compativel", headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == {"modelos": []}


def test_testar_servidor_grava_ferramentas(cliente, monkeypatch):
    config.set_setting("motor_ia", "openai_compativel")

    def testar():
        config.set_setting("openai_ferramentas", "sim")
        return True
    monkeypatch.setattr(motor_openai, "testar_ferramentas", testar)
    monkeypatch.setattr(motor_openai, "listar_modelos", lambda: ["modelo-a"])
    r = cliente.post("/motor/testar", headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == {"conectou": True, "ferramentas": "sim", "modelos": ["modelo-a"]}
    assert config.get_setting("openai_ferramentas", "") == "sim"


def test_testar_servidor_fora_nao_grava(cliente, monkeypatch):
    def fora():
        raise MotorIndisponivel("fora")
    monkeypatch.setattr(motor_openai, "testar_ferramentas", fora)
    monkeypatch.setattr(motor_openai, "listar_modelos", fora)
    r = cliente.post("/motor/testar", headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == {"conectou": False, "ferramentas": "", "modelos": []}
    assert config.get_setting("openai_ferramentas", "") == ""


def test_listar_modelos_do_ollama(monkeypatch):
    class Resp:
        def json(self):
            return {"models": [{"name": "qwen2.5:3b"}, {"name": "llama3.2:3b"}, {}]}
    monkeypatch.setattr(ia_local.requests, "get", lambda *a, **k: Resp())
    assert ia_local.listar_modelos() == ["qwen2.5:3b", "llama3.2:3b"]


def test_listar_modelos_do_ollama_fora_devolve_vazio(monkeypatch):
    def falha(*a, **k):
        raise ConnectionError("fora")
    monkeypatch.setattr(ia_local.requests, "get", falha)
    assert ia_local.listar_modelos() == []


def test_rotas_novas_exigem_chave(cliente):
    assert cliente.get("/motor/modelos").status_code == 401
    assert cliente.post("/motor/testar").status_code == 401


def test_testar_sem_modelo_escolhido_conecta_e_lista_sem_gravar(cliente, monkeypatch):
    config.set_setting("openai_modelo", "")
    monkeypatch.setattr(motor_openai, "listar_modelos", lambda: ["modelo-a", "modelo-b"])
    monkeypatch.setattr(motor_openai.requests, "post", lambda *a, **k: pytest.fail("não testa sem modelo"))
    r = cliente.post("/motor/testar", headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == {"conectou": True, "ferramentas": "", "modelos": ["modelo-a", "modelo-b"]}
    assert config.get_setting("openai_ferramentas", "") == ""


def test_testar_falha_inesperada_vai_para_o_log_com_o_tipo(cliente, monkeypatch, caplog):
    def quebra():
        raise KeyError("segredo-nao-vai-pro-log")
    monkeypatch.setattr(motor_openai, "listar_modelos", quebra)
    with caplog.at_level("WARNING", logger="zane"):
        r = cliente.post("/motor/testar", headers=HEADERS)
    assert r.json() == {"conectou": False, "ferramentas": "", "modelos": []}
    avisos = [x.getMessage() for x in caplog.records if x.levelname == "WARNING"]
    assert any("KeyError" in m for m in avisos)
    assert not any("segredo-nao-vai-pro-log" in m for m in avisos)
