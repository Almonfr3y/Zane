"""Atualizar o Zane: várias requisições ao mesmo tempo sobre um banco antigo."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app import database, lembretes


def _banco_antigo(caminho):
    with sqlite3.connect(caminho) as c:
        # Como todo banco que o Zane já abriu. Sem isto, as conexões disputavam a troca de modo,
        # que o SQLite recusa na hora ("database is locked"), sem respeitar o tempo de espera.
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("DROP TABLE IF EXISTS lembretes")
        c.execute("CREATE TABLE lembretes (id INTEGER PRIMARY KEY, texto TEXT, situacao TEXT, quando REAL)")


def test_duas_requisicoes_juntas_na_primeira_abertura(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "zane.db"))
    for _ in range(15):
        _banco_antigo(database.DB_PATH)
        largada = Barrier(6)

        def abrir(_):
            largada.wait()
            lembretes.init_table()

        with ThreadPoolExecutor(6) as grupo:
            list(grupo.map(abrir, range(6)))
        with sqlite3.connect(database.DB_PATH) as c:
            assert {"evento_id", "evento_inicio", "falta_s"} <= {x[1] for x in c.execute("PRAGMA table_info(lembretes)")}


def test_outro_erro_do_banco_nao_e_escondido(tmp_path):
    with sqlite3.connect(tmp_path / "x.db") as c:
        with pytest.raises(sqlite3.OperationalError):
            database.adicionar_colunas(c, "nao_existe", {"a": "TEXT"})
