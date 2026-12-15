"""
Testes do licenciamento (app/licensing.py).

Usa um par de chaves Ed25519 gerado só para os testes (nunca a chave
privada real do vendedor, que não existe dentro do pacote do produto) -
o teste troca temporariamente a chave PÚBLICA que o módulo usa para
verificar, assina licenças de teste com a chave PRIVADA correspondente,
e confirma que validar_licenca() se comporta corretamente em cada caso.
"""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import licensing


def _gerar_par_de_chaves():
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    pub_b64 = base64.b64encode(
        pub.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    ).decode()
    return priv, pub_b64


def _assinar_licenca(priv: Ed25519PrivateKey, cliente: str, expira_em) -> str:
    """Replica o mesmo formato gerado por zane_vendor_tools/generate_license.py."""
    payload = {"cliente": cliente, "emitida_em": int(time.time()), "expira_em": expira_em}
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    assinatura = priv.sign(payload_bytes)
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode().rstrip("=")
    assinatura_b64 = base64.urlsafe_b64encode(assinatura).decode().rstrip("=")
    return f"{payload_b64}.{assinatura_b64}"


@pytest.fixture
def chave_privada_teste(monkeypatch):
    """Troca a chave pública do módulo por uma de teste, e devolve a privada correspondente."""
    priv, pub_b64 = _gerar_par_de_chaves()
    monkeypatch.setattr(licensing, "PUBLIC_KEY_B64", pub_b64)
    return priv


def test_licenca_vitalicia_valida(chave_privada_teste):
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", None)
    resultado = licensing.validar_licenca(lic)
    assert resultado["valida"] is True
    assert resultado["cliente"] == "Cliente Teste"
    assert resultado["expira_em"] is None


def test_licenca_com_muitos_dias_restantes_nao_avisa(chave_privada_teste):
    expira_em = int(time.time()) + 30 * 86400
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", expira_em)
    resultado = licensing.validar_licenca(lic)
    assert resultado["valida"] is True
    assert resultado["aviso_expiracao"] is False


def test_licenca_perto_de_expirar_dispara_aviso(chave_privada_teste):
    expira_em = int(time.time()) + 3 * 86400  # dentro da janela padrão de 7 dias
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", expira_em)
    resultado = licensing.validar_licenca(lic)
    assert resultado["valida"] is True
    assert resultado["aviso_expiracao"] is True
    assert resultado["dias_restantes"] == pytest.approx(3.0, abs=0.1)


def test_licenca_expirada_e_invalida(chave_privada_teste):
    expira_em = int(time.time()) - 86400  # expirou ontem
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", expira_em)
    resultado = licensing.validar_licenca(lic)
    assert resultado["valida"] is False
    assert resultado["motivo"] == "licença expirada"
    # mesmo expirada, ainda informa de quem era - útil para contato de renovação
    assert resultado["cliente"] == "Cliente Teste"


def test_licenca_vazia_e_invalida(chave_privada_teste):
    resultado = licensing.validar_licenca("")
    assert resultado["valida"] is False
    assert resultado["motivo"] == "formato de licença inválido"


def test_licenca_sem_formato_correto_e_invalida(chave_privada_teste):
    resultado = licensing.validar_licenca("isso-nao-e-uma-licenca-valida")
    assert resultado["valida"] is False


def test_licenca_com_assinatura_corrompida_e_rejeitada(chave_privada_teste):
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", None)
    payload_b64, assinatura_b64 = lic.split(".")
    assinatura_corrompida = assinatura_b64[:-8] + "AAAAAAAA"
    forjada = f"{payload_b64}.{assinatura_corrompida}"
    resultado = licensing.validar_licenca(forjada)
    assert resultado["valida"] is False
    assert "assinatura" in resultado["motivo"]


def test_licenca_com_payload_adulterado_e_rejeitada(chave_privada_teste):
    """
    Simula alguém pegando uma licença de 1 dia e tentando editar o JSON
    para virar uma licença vitalícia, mantendo a assinatura original.
    Como a assinatura cobre o payload inteiro, qualquer alteração - mesmo
    de um único caractere - invalida a verificação.
    """
    expira_em_original = int(time.time()) + 86400
    lic = _assinar_licenca(chave_privada_teste, "Cliente Teste", expira_em_original)
    payload_b64, assinatura_b64 = lic.split(".")

    payload = json.loads(base64.urlsafe_b64decode(payload_b64 + "=="))
    payload["expira_em"] = 9999999999  # tenta forjar validade "eterna"
    payload_adulterado = json.dumps(payload, separators=(",", ":")).encode()
    payload_adulterado_b64 = base64.urlsafe_b64encode(payload_adulterado).decode().rstrip("=")

    adulterada = f"{payload_adulterado_b64}.{assinatura_b64}"
    resultado = licensing.validar_licenca(adulterada)
    assert resultado["valida"] is False


def test_licenca_assinada_por_outra_chave_privada_e_rejeitada(chave_privada_teste):
    """Simula alguém tentando gerar licenças sem ter a chave privada certa."""
    outra_priv, _ = _gerar_par_de_chaves()  # par diferente do que foi configurado como público
    lic_pirata = _assinar_licenca(outra_priv, "Pirata", None)
    resultado = licensing.validar_licenca(lic_pirata)
    assert resultado["valida"] is False


@pytest.mark.parametrize("valor", [None, "", "0", "false"])
def test_por_padrao_a_licenca_nao_e_exigida(monkeypatch, valor):
    monkeypatch.delenv("LICENSE_KEY", raising=False)
    if valor is None:
        monkeypatch.delenv("ZANE_EXIGIR_LICENCA", raising=False)
    else:
        monkeypatch.setenv("ZANE_EXIGIR_LICENCA", valor)
    resultado = licensing.verificar_licenca_do_ambiente()
    assert resultado["valida"] is True
    assert resultado["exigida"] is False


def test_verificar_licenca_do_ambiente_le_variavel_de_ambiente(chave_privada_teste, monkeypatch):
    monkeypatch.setenv("ZANE_EXIGIR_LICENCA", "1")
    lic = _assinar_licenca(chave_privada_teste, "Cliente Env", None)
    monkeypatch.setenv("LICENSE_KEY", lic)
    resultado = licensing.verificar_licenca_do_ambiente()
    assert resultado["valida"] is True
    assert resultado["cliente"] == "Cliente Env"


def test_verificar_licenca_do_ambiente_sem_variavel_e_invalida(monkeypatch):
    monkeypatch.setenv("ZANE_EXIGIR_LICENCA", "1")
    monkeypatch.delenv("LICENSE_KEY", raising=False)
    resultado = licensing.verificar_licenca_do_ambiente()
    assert resultado["valida"] is False
