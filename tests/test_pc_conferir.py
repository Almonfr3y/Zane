"""Travas das ações do PC: o modelo escolhe, mas o nome e o pedido têm que vir da pessoa."""
import pytest

from app import config, ferramentas, pc_conferir


@pytest.mark.parametrize("texto,esperado", [
    ("como instalar o gimp no windows?", True), ("o que é uma pasta compartilhada?", True),
    ("por que o firefox é lento?", True), ("qual a diferença entre firefox e chrome?", True),
    ("Zane, como abro o firefox?", True), ("você sabe como instalar o steam?", True),
    ("me explica como mover arquivos", True), ("how do I install gimp?", True),
    ("onde está o contrato?", False), ("abre o firefox", False),
    ("você pode abrir o firefox?", False), ("abre a pasta Como Fazer", False)])
def test_pergunta(texto, esperado):
    assert pc_conferir.e_pergunta(texto) is esperado


@pytest.mark.parametrize("valor,texto,esperado", [
    ("Firefox", "abre o firefox aí", True), ("boleto.pdf", "move o boleto para Contas", True),
    ("vscode", "abre o vs code", True), ("vs code", "abre o vscode", True),
    ("Imagens", "me mostra minhas fotos", True), ("Área de Trabalho", "abre o desktop", True),
    ("Relatório de Dezembro", "joga o relatorio de dezembro em Documentos", True),
    ("steam", "abre o firefox", False), ("fire", "abre o firefox", False),
    ("firefox developer", "abre o firefox", False), ("a pasta", "abre o firefox", False),
    ("", "abre o firefox", False), (None, "abre", False), (3, "abre 3", False)])
def test_nome_vem_da_pessoa(valor, texto, esperado):
    assert pc_conferir.veio_da_pessoa(valor, texto) is esperado


@pytest.mark.parametrize("valor,esperado", [
    ("o 1", 1), ("2", 2), ("o segundo", 2), ("a primeira opção", 1), ("the first", 1), ("número 3", 3),
    ("boleto 2.pdf", None), ("0", None), ("", None), (None, None)])
def test_numero(valor, esperado):
    assert pc_conferir.numero(valor) == esperado


@pytest.mark.parametrize("texto,esperado", [
    ("cria a pasta Casa e move o boleto para lá", True), ("move o boleto para uma pasta nova chamada Casa", True),
    ("create a folder called Home", True), ("move o boleto para a pasta Casa", False),
    ("move o boleto para a pasta Criação", False)])
def test_pediu_criar_pasta(texto, esperado):
    assert pc_conferir.pediu_criar_pasta(texto) is esperado


@pytest.mark.parametrize("texto,esperado", [
    ("abre o firefox", True), ("Zane, por favor, abre a pasta downloads", True), ("você pode instalar o gimp?", True),
    ("acha o contrato", True), ("onde está o contrato?", True), ("cria uma pasta Casa", True),
    ("como abro o firefox?", False), ("quem escreveu Dom Casmurro?", False), ("cria um evento amanhã", False)])
def test_parece_pedido(texto, esperado):
    assert pc_conferir.parece_pedido(texto) is esperado


def test_oferecidas():
    def nomes(lista):
        return {d["function"]["name"] for d in lista}
    assert ferramentas.oferecidas(False, True) == ferramentas.DEFINICOES
    assert "instalar_app" not in nomes(ferramentas.oferecidas(True, False))
    assert "abrir_app" in nomes(ferramentas.oferecidas(True, False))
    # mover_arquivo existe só por dentro: o modelo pede buscar_arquivo com mover_para.
    assert pc_conferir.NOMES - {"mover_arquivo"} <= nomes(ferramentas.oferecidas(True, True))
    assert "mover_arquivo" not in nomes(ferramentas.oferecidas(True, True))
    assert not pc_conferir.NOMES & nomes(ferramentas.DEFINICOES)  # o treino usa DEFINICOES


def test_ligada_por_padrao(banco_temporario):
    assert config.get_setting("acoes_pc_ativas") == "true"


@pytest.mark.parametrize("texto,pediu", [("quero uma pasta chamada Estudos", True), ("preciso de uma pasta para as notas", True),
                                         ("quero a pasta Estudos", False), ("quero ver uma pasta", False)])
def test_querer_uma_pasta_e_pedir_para_criar(texto, pediu):
    assert pc_conferir.pediu_criar_pasta(texto) is pediu


@pytest.mark.parametrize("texto,so_procura", [
    ("acha o boleto em Documentos", True), ("você consegue achar a ata?", True), ("localiza a ata", True),
    ("onde eu coloquei a ata?", True), ("procura por ata", True),
    ("acha a ata e põe em Reuniões", False), ("procura a ata e move para Reuniões", False),
    ("move a ata para Reuniões", False), ("bota a ata em Reuniões", False), ("a ata vai para Reuniões", False)])
def test_so_procura(texto, so_procura):
    assert pc_conferir.so_procura(texto) is so_procura


@pytest.mark.parametrize("texto", ["bota a ata em Reuniões", "põe a ata em Reuniões", "leva a ata para Reuniões",
                                   "transfere a ata para Reuniões", "arrasta a ata pra Reuniões", "localiza a ata", "cadê a ata?"])
def test_mais_verbos_pulam_o_cache(texto):
    assert pc_conferir.parece_pedido(texto)
