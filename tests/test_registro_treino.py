import json

from app import config, registro_treino
from app.database import get_connection


def test_registro_guarda_modelo_e_argumentos(banco_temporario):
    config.set_setting("modelo_ollama", "modelo-x")
    rid = registro_treino.registrar("marca dentista", "Usuário: oi", "criar_evento",
                                    {"titulo": "Dentista", "local": "São Paulo"}, True, None, "pendente")
    with get_connection() as conn:
        l = conn.execute("SELECT * FROM registro_treino WHERE id = ?", (rid,)).fetchone()
    assert l["modelo"] == "modelo-x"
    assert json.loads(l["argumentos"]) == {"titulo": "Dentista", "local": "São Paulo"}
    assert l["historico"] == "Usuário: oi" and l["valido"] == 1 and l["desfecho"] == "pendente"


def test_registro_invalido_e_atualizar_desfecho(banco_temporario):
    rid = registro_treino.registrar("x", "", "criar_evento", {}, False, "evento_no_passado", "invalido")
    registro_treino.atualizar_desfecho(rid, "falhou")
    with get_connection() as conn:
        l = conn.execute("SELECT * FROM registro_treino WHERE id = ?", (rid,)).fetchone()
    assert l["valido"] == 0 and l["motivo_invalido"] == "evento_no_passado" and l["desfecho"] == "falhou"
