"""
Testes do fluxo de auto-modificação de código (app/self_modification.py).

Esta é a camada mais sensível do Zane - os testes aqui existem para
garantir que as travas de segurança continuam de pé mesmo depois de
qualquer mudança futura no código:

  - nunca aplicar uma mudança com erro de sintaxe
  - nunca aplicar/reverter sem identificar quem fez
  - nunca reverter uma mudança que não seja a mais recente daquele arquivo
  - sempre fazer backup antes de sobrescrever (na aplicação E na reversão)
  - nunca permitir propor mudanças fora da pasta app/

Os testes rodam contra um projeto FALSO e temporário (não tocam no
código real do Zane) - PROJECT_ROOT/BACKUP_DIR/SANDBOX_DIR do módulo são
substituídos por uma pasta de teste para cada execução.
"""
import os
import pytest

from app import self_modification as sm


@pytest.fixture
def projeto_fake(tmp_path, monkeypatch, banco_temporario):
    raiz = tmp_path / "projeto_fake"
    (raiz / "app").mkdir(parents=True)
    arquivo = raiz / "app" / "exemplo.py"
    arquivo.write_text("valor = 1\n")

    monkeypatch.setattr(sm, "PROJECT_ROOT", str(raiz))
    monkeypatch.setattr(sm, "BACKUP_DIR", str(raiz / "data" / "code_backups"))
    monkeypatch.setattr(sm, "SANDBOX_DIR", str(raiz / "data" / "sandbox_test"))
    return raiz


def _ler_arquivo(raiz, caminho_relativo="app/exemplo.py"):
    return (raiz / caminho_relativo).read_text()


# ---------- Propor + testar em sandbox ----------

def test_propor_mudanca_com_sintaxe_valida_fica_tested_ok(projeto_fake):
    resultado = sm.propose_change("app/exemplo.py", "valor = 2\n", "muda o valor")
    assert resultado["status"] == "tested_ok"
    assert "diff" in resultado


def test_propor_mudanca_com_erro_de_sintaxe_fica_tested_fail(projeto_fake):
    resultado = sm.propose_change("app/exemplo.py", "def quebrado(:\n", "proposital, com erro")
    assert resultado["status"] == "tested_fail"


def test_propor_mudanca_nunca_altera_o_arquivo_real(projeto_fake):
    sm.propose_change("app/exemplo.py", "valor = 999\n", "so propondo")
    assert _ler_arquivo(projeto_fake) == "valor = 1\n"  # arquivo real intocado


def test_propor_mudanca_em_arquivo_inexistente_retorna_erro(projeto_fake):
    resultado = sm.propose_change("app/nao_existe.py", "x = 1\n", "x")
    assert resultado["status"] == "erro"


def test_propor_mudanca_fora_da_pasta_app_e_bloqueado(projeto_fake):
    with pytest.raises(ValueError):
        sm.propose_change("config_sensivel.env", "SEGREDO=123\n", "tentando escapar")


def test_propor_mudanca_com_path_traversal_e_bloqueado(projeto_fake):
    with pytest.raises(ValueError):
        sm.propose_change("app/../../../etc/passwd", "hackeado\n", "tentando escapar")


# ---------- Aprovar ----------

def test_nao_e_possivel_aprovar_mudanca_com_sintaxe_invalida(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "def quebrado(:\n", "erro proposital")
    aprovacao = sm.approve_change(proposta["change_id"], "tester")
    assert aprovacao["status"] == "erro"
    assert _ler_arquivo(projeto_fake) == "valor = 1\n"  # nada mudou


def test_aprovar_exige_identificar_quem_aprovou(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    aprovacao = sm.approve_change(proposta["change_id"], "")
    assert aprovacao["status"] == "erro"
    assert _ler_arquivo(projeto_fake) == "valor = 1\n"  # nada mudou


def test_aprovar_mudanca_valida_altera_o_arquivo_real(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    aprovacao = sm.approve_change(proposta["change_id"], "tester")
    assert aprovacao["status"] == "applied"
    assert _ler_arquivo(projeto_fake) == "valor = 2\n"


def test_aprovar_mudanca_cria_backup_em_disco(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    aprovacao = sm.approve_change(proposta["change_id"], "tester")
    assert os.path.isfile(aprovacao["backup"])
    with open(aprovacao["backup"]) as f:
        assert f.read() == "valor = 1\n"  # backup tem o conteúdo ANTERIOR


def test_nao_e_possivel_aprovar_a_mesma_mudanca_duas_vezes(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    segunda_tentativa = sm.approve_change(proposta["change_id"], "tester")
    assert segunda_tentativa["status"] == "erro"


def test_aprovar_change_id_inexistente_retorna_erro(projeto_fake):
    resultado = sm.approve_change(99999, "tester")
    assert resultado["status"] == "erro"


# ---------- Rejeitar ----------

def test_rejeitar_mudanca_nao_altera_arquivo(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    rejeicao = sm.reject_change(proposta["change_id"], "não gostei")
    assert rejeicao["status"] == "rejected"
    assert _ler_arquivo(projeto_fake) == "valor = 1\n"


def test_mudanca_rejeitada_nao_pode_ser_aprovada_depois(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.reject_change(proposta["change_id"], "não gostei")
    aprovacao = sm.approve_change(proposta["change_id"], "tester")
    assert aprovacao["status"] == "erro"


# ---------- Reverter ----------

def test_reverter_exige_identificar_quem_reverteu(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    resultado = sm.revert_change(proposta["change_id"], "")
    assert resultado["status"] == "erro"


def test_reverter_mudanca_aplicada_restaura_conteudo_anterior(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    resultado = sm.revert_change(proposta["change_id"], "tester")
    assert resultado["status"] == "reverted"
    assert _ler_arquivo(projeto_fake) == "valor = 1\n"


def test_reverter_cria_backup_do_estado_pre_reversao(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    resultado = sm.revert_change(proposta["change_id"], "tester")
    assert os.path.isfile(resultado["backup_do_estado_anterior_a_reversao"])


def test_so_e_possivel_reverter_a_mudanca_mais_recente_do_arquivo(projeto_fake):
    proposta_a = sm.propose_change("app/exemplo.py", "valor = 2\n", "mudanca A")
    sm.approve_change(proposta_a["change_id"], "tester")

    proposta_b = sm.propose_change("app/exemplo.py", "valor = 3\n", "mudanca B")
    sm.approve_change(proposta_b["change_id"], "tester")

    # tenta reverter A (não é a mais recente) - deve ser recusado
    tentativa = sm.revert_change(proposta_a["change_id"], "tester")
    assert tentativa["status"] == "erro"
    assert _ler_arquivo(projeto_fake) == "valor = 3\n"  # nada mudou


def test_revert_last_change_reverte_a_mais_recente_automaticamente(projeto_fake):
    proposta_a = sm.propose_change("app/exemplo.py", "valor = 2\n", "mudanca A")
    sm.approve_change(proposta_a["change_id"], "tester")

    proposta_b = sm.propose_change("app/exemplo.py", "valor = 3\n", "mudanca B")
    sm.approve_change(proposta_b["change_id"], "tester")

    resultado = sm.revert_last_change("tester")
    assert resultado["status"] == "reverted"
    assert resultado["change_id"] == proposta_b["change_id"]
    assert _ler_arquivo(projeto_fake) == "valor = 2\n"  # voltou para o estado de A


def test_nao_e_possivel_reverter_mudanca_que_nunca_foi_aplicada(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "so proposta, nunca aprovada")
    resultado = sm.revert_change(proposta["change_id"], "tester")
    assert resultado["status"] == "erro"


def test_nao_e_possivel_reverter_a_mesma_mudanca_duas_vezes(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    sm.revert_change(proposta["change_id"], "tester")
    segunda_tentativa = sm.revert_change(proposta["change_id"], "tester")
    assert segunda_tentativa["status"] == "erro"


def test_revert_last_change_sem_nenhuma_mudanca_aplicada_retorna_erro(projeto_fake):
    resultado = sm.revert_last_change("tester")
    assert resultado["status"] == "erro"


# ---------- Listagens ----------

def test_list_pending_changes_nao_inclui_mudancas_ja_decididas(projeto_fake):
    pendente = sm.propose_change("app/exemplo.py", "valor = 2\n", "fica pendente")
    aplicada = sm.propose_change("app/exemplo.py", "valor = 3\n", "vai ser aplicada")
    sm.approve_change(aplicada["change_id"], "tester")

    pendentes = sm.list_pending_changes()
    ids_pendentes = {p["id"] for p in pendentes}
    assert pendente["change_id"] in ids_pendentes
    assert aplicada["change_id"] not in ids_pendentes


def test_list_applied_changes_inclui_aplicadas_e_revertidas(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "ok")
    sm.approve_change(proposta["change_id"], "tester")
    sm.revert_change(proposta["change_id"], "tester")

    aplicadas = sm.list_applied_changes()
    item = next(a for a in aplicadas if a["id"] == proposta["change_id"])
    assert item["status"] == "reverted"


# ---------- Atualização do Zane (o app desktop troca a pasta app/) ----------

def test_proposta_feita_antes_de_o_arquivo_mudar_nao_pode_ser_aprovada(projeto_fake):
    """A proposta guarda o arquivo inteiro: aprovada depois de uma atualização, traria o arquivo velho de volta."""
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "x")
    (projeto_fake / "app" / "exemplo.py").write_text("valor = 1\nnovidade = True\n")
    resultado = sm.approve_change(proposta["change_id"], approved_by="teste")
    assert resultado["status"] == "erro"
    assert _ler_arquivo(projeto_fake) == "valor = 1\nnovidade = True\n"


def test_proposta_de_arquivo_que_nao_existe_mais_nao_pode_ser_aprovada(projeto_fake):
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "x")
    (projeto_fake / "app" / "exemplo.py").unlink()
    assert sm.approve_change(proposta["change_id"], approved_by="teste")["status"] == "erro"


def test_mudanca_de_antes_da_atualizacao_nao_pode_ser_revertida(projeto_fake):
    """O app desktop tira data/code_backups do lugar ao atualizar."""
    proposta = sm.propose_change("app/exemplo.py", "valor = 2\n", "x")
    sm.approve_change(proposta["change_id"], approved_by="teste")
    (projeto_fake / "data" / "code_backups").rename(projeto_fake / "guardado")
    (projeto_fake / "app" / "exemplo.py").write_text("valor = 3\n")
    assert sm.revert_last_change("teste")["status"] == "erro"
    assert _ler_arquivo(projeto_fake) == "valor = 3\n"


def test_sandbox_ignora_os_backends_guardados_em_backups(projeto_fake):
    antigo = projeto_fake / "backups" / "backend-1.2.0" / "app"
    antigo.mkdir(parents=True)
    (antigo / "velho.py").write_text("def quebrado(:\n")
    assert sm.propose_change("app/exemplo.py", "valor = 2\n", "x")["status"] == "tested_ok"
