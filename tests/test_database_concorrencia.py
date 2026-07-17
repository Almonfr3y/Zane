"""
Testes de concorrência de escrita no banco (app/database.py).

O SQLite, no modo padrão, serializa escritas e pode falhar com
"database is locked" sob concorrência real (múltiplas threads/processos
escrevendo ao mesmo tempo). O Zane ativa WAL + busy_timeout em toda
conexão - isso não troca o SQLite por um banco multi-writer de verdade,
mas absorve picos de concorrência leves/moderados sem erro.

Este teste teria FALHADO antes dessa mudança (replicável removendo os
PRAGMAs de app/database.py) - existe para impedir que essa proteção seja
removida silenciosamente numa refatoração futura.
"""
import threading
import pytest

from app import database


def test_modo_wal_esta_ativo(banco_temporario):
    with database.get_connection() as conn:
        modo = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert modo == "wal"


def test_escritas_concorrentes_nao_falham(banco_temporario):
    """
    Várias threads inserindo ao mesmo tempo, com BEGIN IMMEDIATE (pega o
    lock de escrita desde o início da transação - o cenário mais propenso
    a gerar contenção). Sem WAL/busy_timeout, a maioria falharia com
    'database is locked'.
    """
    erros = []
    qtd_threads = 20

    def escrever(n):
        try:
            with database.get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "INSERT INTO command_log (input_text, route, response_text, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (f"comando-{n}", "local", "resposta", "2026-01-01T00:00:00"),
                )
                conn.commit()
        except Exception as e:  # noqa: BLE001 - queremos capturar e contar, não propagar
            erros.append(str(e))

    threads = [threading.Thread(target=escrever, args=(i,)) for i in range(qtd_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert erros == [], f"{len(erros)} escrita(s) falharam por concorrência: {erros[:1]}"

    with database.get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) as c FROM command_log").fetchone()["c"]
    assert total == qtd_threads


def test_busy_timeout_configuravel_por_variavel_de_ambiente(banco_temporario, monkeypatch):
    monkeypatch.setattr(database, "BUSY_TIMEOUT_MS", 1234)
    with database.get_connection() as conn:
        valor = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    assert valor == 1234
