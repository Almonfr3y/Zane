"""Pastas, busca e listas das ações do PC. Tudo numa home temporária: nada da home real é lido."""
import os

import pytest

from app import pc_arquivos, pc_listas

XDG = {"DOWNLOAD": "Downloads", "DOCUMENTS": "Documentos", "PICTURES": "Imagens", "MUSIC": "Músicas",
       "VIDEOS": "Vídeos", "DESKTOP": "Área de trabalho"}


@pytest.fixture
def casa(tmp_path, monkeypatch, banco_temporario):
    casa = tmp_path / "casa"
    for pasta in XDG.values():
        (casa / pasta).mkdir(parents=True)
    monkeypatch.setattr(pc_arquivos, "casa", lambda: casa)
    monkeypatch.setattr(pc_arquivos, "_pasta_xdg", lambda nome: casa / XDG[nome])
    return casa


def cria(casa, *caminhos, quando=None):
    for i, c in enumerate(caminhos):
        p = casa / c
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(c)
        if quando:
            os.utime(p, (quando + i, quando + i))


def nomes(achados):
    return [pc_arquivos.mostrar(p) for p in achados]


def test_busca_ordena_e_ignora_ocultos(casa):
    cria(casa, "Documentos/contrato aluguel.pdf", "Downloads/contrato.pdf", ".cache/contrato aluguel.pdf",
         "proj/node_modules/contrato aluguel.js", "proj/venv/contrato aluguel.py", "Documentos/.contrato aluguel.swp")
    achados, parcial = pc_arquivos.buscar("contrato aluguel")
    assert nomes(achados) == ["Documentos/contrato aluguel.pdf", "Downloads/contrato.pdf"]
    assert parcial is False


def test_busca_sem_acento_e_pelo_mais_recente(casa):
    cria(casa, "a/relatório.txt", "b/Relatorio.txt", quando=1000)
    assert nomes(pc_arquivos.buscar("RELATÓRIO")[0]) == ["b/Relatorio.txt", "a/relatório.txt"]


def test_busca_usa_o_tipo_do_arquivo(casa):
    cria(casa, "Documentos/faculdade.docx", "Downloads/faculdade.pdf")
    assert nomes(pc_arquivos.buscar("pdf faculdade")[0])[0] == "Downloads/faculdade.pdf"


def test_busca_limita_e_nao_casa_pedaco_de_palavra_comum(casa):
    cria(casa, *[f"n/nota {i}.txt" for i in range(9)], "n/de.txt")
    assert len(pc_arquivos.buscar("nota de")[0]) == 5
    assert nomes(pc_arquivos.buscar("de")[0]) == []


def test_busca_nao_segue_link_para_fora(casa, tmp_path):
    cria(tmp_path, "fora/segredo.txt")
    (casa / "atalho").symlink_to(tmp_path / "fora")
    (casa / "segredo.txt").symlink_to(tmp_path / "fora/segredo.txt")
    assert pc_arquivos.buscar("segredo") == ([], False)


def test_busca_com_prazo_zero_e_parcial(casa):
    assert pc_arquivos.buscar("x", prazo_s=0)[1] is True


def test_pasta_sem_permissao_nao_quebra(casa):
    cria(casa, "trancada/x.txt", "livre/x.txt")
    (casa / "trancada").chmod(0)
    try:
        assert nomes(pc_arquivos.buscar("x.txt")[0]) == ["livre/x.txt"]
    finally:
        (casa / "trancada").chmod(0o700)


@pytest.mark.parametrize("nome,pasta", [("fotos", "Imagens"), ("Downloads", "Downloads"), ("a pasta de músicas", "Músicas"),
                                        ("área de trabalho", "Área de trabalho"), ("documentos", "Documentos")])
def test_pastas_pessoais(casa, nome, pasta):
    assert pc_arquivos.achar_pastas(nome) == [casa / pasta]


def test_pasta_pelo_nome(casa, tmp_path):
    for p in ("Projetos/Zane", "a/Casa", "b/casa", ".oculta/Casa"):
        (casa / p).mkdir(parents=True)
    (tmp_path / "fora/Casa").mkdir(parents=True)
    (casa / "c").symlink_to(tmp_path / "fora")
    assert pc_arquivos.achar_pastas("zane") == [casa / "Projetos/Zane"]
    assert len(pc_arquivos.achar_pastas("casa")) == 2
    assert pc_arquivos.achar_pastas("Projetos/Zane") == [casa / "Projetos/Zane"]
    assert pc_arquivos.achar_pastas("não existe") == []
    assert pc_arquivos.achar_pastas("minha pasta pessoal") == [casa]


def test_dentro_da_casa(casa, tmp_path):
    (casa / "atalho").symlink_to(tmp_path)
    assert pc_arquivos.dentro_da_casa(casa / "Downloads") is True
    assert pc_arquivos.dentro_da_casa(casa / "atalho") is False
    assert pc_arquivos.dentro_da_casa(casa / "Downloads/../..") is False
    assert pc_arquivos.dentro_da_casa(casa / ".ssh") is False


@pytest.mark.parametrize("nome", ["../fora", "a/b", ".oculta", "", "   ", "a\0b", "a\nb", "x" * 300])
def test_nome_de_pasta_invalido(casa, nome):
    assert pc_arquivos.criar_pasta(nome, None, "c1") == (None, "pc_nome_de_pasta_invalido")


def test_criar_pasta(casa):
    feito, motivo = pc_arquivos.criar_pasta(" Casa ", None, "c1")
    assert motivo is None and feito["caminho"] == casa / "Documentos/Casa" and feito["caminho"].is_dir()
    assert isinstance(feito["id"], int)
    assert pc_arquivos.criar_pasta("Casa", None, "c1") == (None, "pc_pasta_ja_existe")
    assert pc_arquivos.criar_pasta("Nova", casa / "Downloads", "c1")[0]["caminho"] == casa / "Downloads/Nova"


def test_criar_pasta_fora_da_casa(casa, tmp_path):
    assert pc_arquivos.criar_pasta("Casa", tmp_path, "c1") == (None, "pc_fora_da_casa")
    assert not (tmp_path / "Casa").exists()


def test_listas_por_conversa_e_com_validade(banco_temporario, monkeypatch):
    pc_listas.guardar("c1", "mover", ["/a", "/b"], {"destino": "/d"})
    assert pc_listas.ultima("c1") == {"acao": "mover", "itens": ["/a", "/b"], "extra": {"destino": "/d"}}
    assert pc_listas.ultima("c2") is None
    pc_listas.guardar("c1", None, ["/c"])
    assert pc_listas.ultima("c1") == {"acao": None, "itens": ["/c"], "extra": {}}
    agora = pc_listas._agora()
    monkeypatch.setattr(pc_listas, "_agora", lambda: agora + 601)
    assert pc_listas.ultima("c1") is None


def test_esquecer_lista(banco_temporario):
    pc_listas.guardar("c1", None, ["/a"])
    pc_listas.esquecer("c1")
    assert pc_listas.ultima("c1") is None
