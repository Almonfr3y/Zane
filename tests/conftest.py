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
# Porta fechada: um teste que esqueça de simular o Ollama falha na hora, em vez
# de usar (e esperar) o Ollama de verdade de quem roda a suíte.
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"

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


ARTIGOS_ZIM_TESTE = {
    "Dom_Casmurro": ("Dom Casmurro", "Dom Casmurro é um romance de Machado de Assis, publicado em 1899.",
                     "Narrado por Bento Santiago, o livro trata do ciúme."),
    "Austrália": ("Austrália", "A Austrália é um país da Oceania cuja capital é Camberra.",
                  "Sydney é a maior cidade do país."),
    "Bandeira_da_Austrália": ("Bandeira da Austrália",
                              "A bandeira da capital da Austrália: capital, capital, Austrália, Austrália, capital.",
                              "Bandeira."),
    "Segunda_Guerra_Mundial": ("Segunda Guerra Mundial",
                               "A Segunda Guerra Mundial foi um conflito global que terminou em 1945.", "Mais."),
    "Georg_Stumme": ("Georg Stumme", "Georg Stumme foi um general na Segunda Guerra Mundial; a Segunda Guerra "
                     "Mundial terminou; Segunda Guerra Mundial ano terminou ano terminou.", "Mais."),
    "Fotossíntese": ("Fotossíntese", "Fotossíntese é o processo pelo qual as plantas produzem glicose usando luz.",
                     "Ela libera oxigênio."),
}


@pytest.fixture(scope="session")
def zim_teste(tmp_path_factory):
    """Arquivo ZIM pequeno, com índice de texto completo, criado com o libzim."""
    from libzim.writer import Creator, Hint, Item, StringProvider

    class Artigo(Item):
        def __init__(self, caminho, titulo, html):
            super().__init__()
            self.caminho, self.titulo, self.html = caminho, titulo, html

        def get_path(self):
            return self.caminho

        def get_title(self):
            return self.titulo

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return StringProvider(self.html)

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    arquivo = str(tmp_path_factory.mktemp("zim") / "teste.zim")
    with Creator(arquivo).config_indexing(True, "por") as criador:
        criador.set_mainpath("Dom_Casmurro")
        for caminho, (titulo, intro, resto) in ARTIGOS_ZIM_TESTE.items():
            html = (f"<html><head><title>{titulo}</title></head><body><h1>{titulo}</h1>"
                    f"<p>{intro}</p><h2>Mais</h2><p>{resto}</p></body></html>")
            criador.add_item(Artigo(caminho, titulo, html))
        criador.add_metadata("Language", "por")
        criador.add_metadata("Title", "Teste")
    return arquivo
