"""O que a pessoa pede para guardar sobre ela: banco, chat, API, privacidade. Sem modelo."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config, database, main, motor_ia, orchestrator, response_cache, sobre_voce
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)


@pytest.fixture
def diz(ambiente, modelo):  # noqa: F811
    return lambda texto, conversa="c": orchestrator.handle_command(texto, conversation_id=conversa)


def textos():
    return [f["texto"] for f in sobre_voce.todos()]


def test_guardar_mostrar_e_esquecer(diz, modelo):  # noqa: F811
    r = diz("guarda que eu sou alérgico a dipirona")
    assert r["source"] == "sobre_voce" and "alérgico a dipirona" in r["response"]
    assert "alérgico a dipirona" in diz("o que você sabe sobre mim?")["response"]
    assert "Esqueci" in diz("esquece o que eu falei sobre a dipirona")["response"]
    assert textos() == [] and modelo["chamadas"] == []


def test_o_modelo_local_recebe_os_fatos(diz, modelo):  # noqa: F811
    diz("guarda que eu não como carne")
    diz("sugere um jantar para mim")
    assert "eu não como carne" in modelo["chamadas"][-1]["prompt"]


def test_sem_fatos_o_prompt_nao_muda(diz, modelo):  # noqa: F811
    diz("sugere um jantar")
    assert "contou sobre ela mesma" not in modelo["chamadas"][-1]["prompt"]


def test_claude_nao_recebe_os_fatos(ambiente):  # noqa: F811
    sobre_voce.guardar("eu não como carne")
    assert "carne" in sobre_voce.contexto(motor_ia.e_local("ollama"))
    assert sobre_voce.contexto(motor_ia.e_local("claude")) == ""


def test_esquecer_nao_deixa_rastro_no_banco(diz):
    """Nem no histórico (que pode ir ao Claude), nem no log, nem no registro de treino."""
    diz("guarda que eu sou alérgico a xilocaína")
    diz("o que você sabe sobre mim?")
    diz("esquece que eu sou alérgico a xilocaína")
    with sqlite3.connect(database.DB_PATH) as c:
        for (tabela,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            assert "xiloca" not in str(c.execute(f'SELECT * FROM "{tabela}"').fetchall()), tabela


def test_resposta_antiga_nao_vence_o_fato_novo(diz, modelo):  # noqa: F811
    response_cache.set_cached("qual é o nome do meu irmão?", "João")
    assert diz("qual é o nome do meu irmão?")["response"] == "João"
    diz("guarda que meu irmão se chama Pedro")
    assert diz("qual é o nome do meu irmão?")["source"] == "ia_local"


def test_fato_unico_e_trocado_e_os_outros_somam(ambiente):  # noqa: F811
    assert sobre_voce.guardar("meu telefone é 1111")["situacao"] == "guardado"
    r = sobre_voce.guardar("meu telefone é 2222")
    assert (r["situacao"], r["antes"]) == ("trocado", "meu telefone é 1111")
    sobre_voce.guardar("meu irmão se chama João")
    assert sobre_voce.guardar("meu irmão se chama Pedro")["situacao"] == "trocado"
    sobre_voce.guardar("meu irmão é médico")
    sobre_voce.guardar("meu irmão é alto")
    assert textos() == ["meu telefone é 2222", "meu irmão se chama Pedro", "meu irmão é médico", "meu irmão é alto"]
    assert sobre_voce.guardar("Meu irmão é alto.")["situacao"] == "ja_tinha"


def test_senha_nao_e_guardada(diz):
    assert "senhas" in diz("guarda que a senha do wifi é banana123")["response"]
    assert textos() == []


def test_esquecer_o_que_serve_para_varios_pergunta_qual(diz):
    diz("guarda que meu irmão é médico")
    diz("guarda que meu irmão é alto")
    r = diz("esquece o que você sabe sobre meu irmão")["response"]
    assert "Qual" in r and len(textos()) == 2


def test_esquecer_algo_que_nao_existe_nao_apaga_nada(diz):
    diz("guarda que eu não como carne")
    assert "Não tenho nada" in diz("esquece que eu sou canhoto")["response"]
    assert len(textos()) == 1


def test_esquecer_tudo_pede_confirmacao(diz):
    diz("guarda que eu não como carne")
    assert "confirmar" in diz("esquece tudo o que você sabe sobre mim")["response"]
    assert len(textos()) == 1
    diz("sim, esquece tudo sobre mim")
    assert textos() == []


def test_lembretes_continuam_sendo_lembretes(diz):
    assert diz("anota que preciso comprar pão")["source"] == "lembrete"
    assert diz("me lembra que o João vem às 23h59")["source"] == "lembrete"
    assert textos() == []


def test_api(ambiente, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEY", "k")
    c, h = TestClient(main.app), {"X-API-Key": "k"}
    assert c.get("/sobre-voce").status_code in (401, 403)
    assert c.post("/sobre-voce", json={"texto": "eu calço 38"}, headers=h).status_code == 201
    fato = c.get("/sobre-voce", headers=h).json()[0]
    assert fato["texto"] == "eu calço 38"
    assert c.post("/sobre-voce", json={"texto": "meu pin é 1234"}, headers=h).status_code == 400
    assert c.post("/sobre-voce", json={"texto": "x" * 300}, headers=h).status_code == 400
    assert c.delete(f"/sobre-voce/{fato['id']}", headers=h).status_code == 200
    assert c.delete(f"/sobre-voce/{fato['id']}", headers=h).status_code == 404
