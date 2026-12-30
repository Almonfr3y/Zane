"""Mover e desfazer: sempre arquivos de verdade, numa home temporária."""
import errno
import os

import pytest

from app import pc_arquivos
from tests.test_pc_arquivos import casa, cria  # noqa: F401 (fixture)


@pytest.fixture
def boleto(casa):
    cria(casa, "Downloads/boleto.pdf", quando=1000)
    return casa / "Downloads/boleto.pdf"


def conteudo(p):
    return p.read_text()


def test_move_e_desfaz(casa, boleto):
    feito, motivo = pc_arquivos.mover(boleto, casa / "Documentos", "c1")
    novo = casa / "Documentos/boleto.pdf"
    assert motivo is None and feito["de"] == boleto and feito["para"] == novo and feito["pasta_criada"] is None
    assert not boleto.exists() and conteudo(novo) == "Downloads/boleto.pdf"
    assert pc_arquivos.ultimo_movimento("c1") == feito["id"] and pc_arquivos.ultimo_movimento("c2") is None
    desfeito, motivo = pc_arquivos.desfazer(feito["id"])
    assert motivo is None and desfeito["para"] == boleto
    assert conteudo(boleto) == "Downloads/boleto.pdf" and not novo.exists()
    assert pc_arquivos.desfazer(feito["id"]) == (None, "pc_ja_desfeito")
    assert pc_arquivos.ultimo_movimento("c1") is None


def test_movimento_inexistente(casa):
    assert pc_arquivos.desfazer(999) == (None, "pc_nada_para_desfazer")


def test_nao_sobrescreve(casa, boleto):
    cria(casa, "Documentos/boleto.pdf")
    assert pc_arquivos.mover(boleto, casa / "Documentos", "c1") == (None, "pc_destino_ocupado")
    assert conteudo(boleto) == "Downloads/boleto.pdf" and conteudo(casa / "Documentos/boleto.pdf") == "Documentos/boleto.pdf"


@pytest.mark.parametrize("outro_disco", [False, True])
def test_destino_criado_no_meio(casa, boleto, monkeypatch, outro_disco):
    ligar = os.link

    def link(origem, destino, **k):
        cria(casa, "Documentos/boleto.pdf")  # outro programa criou agora
        if outro_disco:
            raise OSError(errno.EXDEV, "outro disco")
        return ligar(origem, destino, **k)
    monkeypatch.setattr(os, "link", link)
    assert pc_arquivos.mover(boleto, casa / "Documentos", "c1") == (None, "pc_destino_ocupado")
    assert conteudo(boleto) == "Downloads/boleto.pdf" and conteudo(casa / "Documentos/boleto.pdf") == "Documentos/boleto.pdf"


def test_ja_esta_na_pasta(casa, boleto):
    assert pc_arquivos.mover(boleto, casa / "Downloads", "c1") == (None, "pc_ja_esta_la")
    assert boleto.exists()


def test_destino_nao_existe(casa, boleto):
    assert pc_arquivos.mover(boleto, casa / "Documentos/Casa", "c1") == (None, "pc_pasta_nao_existe")
    feito, motivo = pc_arquivos.mover(boleto, casa / "Documentos/Casa", "c1", criar_destino=True)
    assert motivo is None and feito["pasta_criada"] == casa / "Documentos/Casa"
    assert conteudo(casa / "Documentos/Casa/boleto.pdf") == "Downloads/boleto.pdf"


def test_pasta_criada_some_se_o_movimento_falha(casa, boleto, monkeypatch):
    def link(*a, **k):
        raise OSError(errno.EACCES, "não pode")
    monkeypatch.setattr(os, "link", link)
    assert pc_arquivos.mover(boleto, casa / "Documentos/Casa", "c1", criar_destino=True) == (None, "pc_sem_permissao")
    assert not (casa / "Documentos/Casa").exists() and boleto.exists()


def test_fora_da_casa(casa, boleto, tmp_path):
    cria(tmp_path, "fora/x.txt")
    assert pc_arquivos.mover(boleto, tmp_path / "fora", "c1") == (None, "pc_fora_da_casa")
    assert pc_arquivos.mover(tmp_path / "fora/x.txt", casa / "Documentos", "c1") == (None, "pc_fora_da_casa")
    (casa / "atalho").symlink_to(tmp_path / "fora")
    assert pc_arquivos.mover(boleto, casa / "atalho", "c1") == (None, "pc_fora_da_casa")
    assert boleto.exists() and (tmp_path / "fora/x.txt").exists()


def test_so_arquivo_comum(casa, boleto):
    (casa / "link.pdf").symlink_to(boleto)
    assert pc_arquivos.mover(casa / "link.pdf", casa / "Documentos", "c1") == (None, "pc_nao_e_arquivo")
    assert pc_arquivos.mover(casa / "Imagens", casa / "Documentos", "c1") == (None, "pc_nao_e_arquivo")
    assert pc_arquivos.mover(casa / "sumiu.pdf", casa / "Documentos", "c1") == (None, "pc_nao_e_arquivo")


@pytest.mark.parametrize("codigo", [errno.EXDEV, errno.EPERM, errno.ENOTSUP])
def test_entre_discos(casa, boleto, monkeypatch, codigo):
    def link(*a, **k):
        raise OSError(codigo, "sem link")
    monkeypatch.setattr(os, "link", link)
    feito, motivo = pc_arquivos.mover(boleto, casa / "Documentos", "c1")
    assert motivo is None and not boleto.exists()
    assert conteudo(feito["para"]) == "Downloads/boleto.pdf" and feito["para"].stat().st_mtime == 1000
    assert pc_arquivos.desfazer(feito["id"])[1] is None and conteudo(boleto) == "Downloads/boleto.pdf"


def test_copia_falha_no_meio(casa, boleto, monkeypatch):
    def link(*a, **k):
        raise OSError(errno.EXDEV, "outro disco")

    def fsync(_):
        raise OSError(errno.ENOSPC, "disco cheio")
    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(os, "fsync", fsync)
    assert pc_arquivos.mover(boleto, casa / "Documentos", "c1") == (None, "pc_disco_cheio")
    assert conteudo(boleto) == "Downloads/boleto.pdf" and os.listdir(casa / "Documentos") == []


def test_origem_que_nao_sai_nao_deixa_copia(casa, boleto, monkeypatch):
    apagar = os.unlink

    def unlink(p, **k):
        if str(p) == str(boleto):
            raise OSError(errno.EACCES, "não pode")
        return apagar(p, **k)
    monkeypatch.setattr(os, "unlink", unlink)
    assert pc_arquivos.mover(boleto, casa / "Documentos", "c1") == (None, "pc_sem_permissao")
    assert boleto.exists() and os.listdir(casa / "Documentos") == []


def test_nao_desfaz_arquivo_alterado(casa, boleto):
    feito, _ = pc_arquivos.mover(boleto, casa / "Documentos", "c1")
    feito["para"].write_text("editado")
    assert pc_arquivos.desfazer(feito["id"]) == (None, "pc_arquivo_mudou")
    assert conteudo(feito["para"]) == "editado" and not boleto.exists()
    feito["para"].unlink()
    assert pc_arquivos.desfazer(feito["id"]) == (None, "pc_arquivo_mudou")


def test_nao_desfaz_com_origem_ocupada(casa, boleto):
    feito, _ = pc_arquivos.mover(boleto, casa / "Documentos", "c1")
    cria(casa, "Downloads/boleto.pdf")
    assert pc_arquivos.desfazer(feito["id"]) == (None, "pc_origem_ocupada")
    assert feito["para"].exists()
    boleto.unlink()
    assert pc_arquivos.desfazer(feito["id"])[1] is None  # liberou: ainda dá para desfazer


@pytest.mark.parametrize("com_outro", [False, True])
def test_desfazer_remove_pasta_so_se_vazia(casa, boleto, com_outro):
    casa_nova = casa / "Documentos/Casa"
    feito, _ = pc_arquivos.mover(boleto, casa_nova, "c1", criar_destino=True)
    if com_outro:
        cria(casa, "Documentos/Casa/outro.txt")
    assert pc_arquivos.desfazer(feito["id"])[1] is None
    assert boleto.exists() and casa_nova.exists() is com_outro


def test_desfazer_pasta_criada(casa):
    feito, _ = pc_arquivos.criar_pasta("Casa", None, "c1")
    cria(casa, "Documentos/Casa/x.txt")
    assert pc_arquivos.desfazer(feito["id"]) == (None, "pc_pasta_com_coisas")
    (feito["caminho"] / "x.txt").unlink()
    assert pc_arquivos.desfazer(feito["id"])[1] is None and not feito["caminho"].exists()


def test_desfazer_duas_vezes_ao_mesmo_tempo(casa, boleto):
    from concurrent.futures import ThreadPoolExecutor
    feito, _ = pc_arquivos.mover(boleto, casa / "Documentos", "c1")
    with ThreadPoolExecutor(4) as grupo:
        motivos = [m for _, m in grupo.map(pc_arquivos.desfazer, [feito["id"]] * 4)]
    assert motivos.count(None) == 1 and boleto.exists()
