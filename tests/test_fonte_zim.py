"""Busca no arquivo ZIM da Wikipédia (offline)."""
from app import fonte_zim


def test_acha_artigo_pela_busca(zim_teste):
    r = fonte_zim.buscar(zim_teste, "escreveu Dom Casmurro")
    assert r[0]["titulo"] == "Dom Casmurro"
    assert "Machado de Assis" in r[0]["texto"]
    assert r[0]["tipo"] == "offline"
    assert r[0]["url"].startswith("/fonte/artigo/")
    assert "<" not in r[0]["texto"]


def test_trecho_e_so_a_introducao(zim_teste):
    r = fonte_zim.buscar(zim_teste, "Dom Casmurro")
    assert "ciúme" not in r[0]["texto"]


def test_limita_quantidade(zim_teste):
    assert len(fonte_zim.buscar(zim_teste, "Austrália", n=1)) == 1


def test_sem_resultado_devolve_lista_vazia(zim_teste):
    assert fonte_zim.buscar(zim_teste, "Xyzzyquux") == []


def test_arquivo_inexistente_ou_corrompido_devolve_lista_vazia(tmp_path):
    ruim = tmp_path / "ruim.zim"
    ruim.write_bytes(b"lixo")
    assert fonte_zim.buscar(str(ruim), "Dom Casmurro") == []
    assert fonte_zim.buscar(str(tmp_path / "nao.zim"), "Dom Casmurro") == []


def test_artigo_html(zim_teste):
    caminho = fonte_zim.buscar(zim_teste, "Dom Casmurro")[0]["url"].removeprefix("/fonte/artigo/")
    assert b"Machado de Assis" in fonte_zim.artigo_html(zim_teste, caminho)
    assert fonte_zim.artigo_html(zim_teste, "nao/existe") is None


# Medido no ZIM real: o texto completo não prioriza o artigo do assunto.
def test_artigo_do_assunto_vem_primeiro(zim_teste):
    assert fonte_zim.buscar(zim_teste, "capital Austrália")[0]["titulo"] == "Austrália"
    assert fonte_zim.buscar(zim_teste, "ano terminou Segunda Guerra Mundial")[0]["titulo"] == "Segunda Guerra Mundial"


def test_assunto_em_minusculas(zim_teste):
    assert fonte_zim.buscar(zim_teste, "fotossíntese")[0]["titulo"] == "Fotossíntese"
