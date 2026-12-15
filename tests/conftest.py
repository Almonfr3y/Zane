"""
Configuração compartilhada da suíte de testes do Zane.

Define variáveis de ambiente ANTES de qualquer "import app.*" acontecer
(alguns módulos leem essas variáveis no momento do import, não a cada
chamada), e fornece fixtures de isolamento - cada teste recebe um banco
de dados próprio, sem nenhum dado de outro teste ou da instância real.

Roda 100% offline: nenhum teste aqui depende de internet (nem da memória
vetorial/ChromaDB, que exige rede na primeira execução) - mantém a suíte
confiável mesmo em ambientes restritos.
"""
import os
import sys
import tempfile

# Precisa vir ANTES de qualquer import de app.* - vários módulos leem
# essas variáveis de ambiente uma única vez, no momento do import.
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-test-fake-key-not-real")
os.environ.setdefault("API_KEY", "test-api-key")
os.environ.setdefault("ZANE_LOG_DIR", os.path.join(tempfile.gettempdir(), "zane_test_logs"))
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault("ZANE_AGENDADOR", "0")
os.environ.setdefault("ZANE_AQUECER_MODELO", "0")
os.environ.setdefault("ZANE_PREPARAR_MEMORIA", "0")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from app import database, config


@pytest.fixture
def banco_temporario(tmp_path, monkeypatch):
    """
    Cada teste que usar esta fixture recebe um banco SQLite novo e vazio,
    com as configurações padrão já garantidas - sem nenhum dado de outro
    teste vazando para dentro.
    """
    db_path = str(tmp_path / "zane_test.db")
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.init_db()
    config.ensure_defaults()
    return db_path
