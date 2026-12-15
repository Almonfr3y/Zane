"""
Validação de licença do Zane.

Este módulo só VERIFICA licenças - ele contém apenas a chave PÚBLICA, que
não permite gerar novas licenças, só confirmar que uma licença foi
realmente emitida por quem tem a chave privada correspondente.

A licença é verificada 100% offline - nenhuma chamada de rede é feita
para validar. Isso significa que não há como revogar uma licença já
emitida remotamente nesta versão (ver vendor_tools/README.md do lado do
vendedor para mais detalhes sobre essa limitação).

Hoje a licença NÃO é exigida: o Zane é livre para todos. O mecanismo fica
pronto para o futuro e volta a valer com ZANE_EXIGIR_LICENCA=1 no .env.
"""
import base64
import json
import os
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

# Chave pública do vendedor - segura para distribuir junto com o produto.
# Troque este valor pela chave pública gerada nas suas ferramentas de venda.
PUBLIC_KEY_B64 = "xC+9A3nvlEAKlADH5ScBER3T7CoTAp/uWTvetqjNSfU="

# Quantos dias antes da expiração o Zane começa a avisar (no log, na API e
# no painel) - dá tempo do cliente renovar antes da API parar de funcionar.
AVISO_EXPIRACAO_DIAS = int(os.getenv("LICENSE_WARNING_DAYS", "7"))


def _carregar_chave_publica() -> Ed25519PublicKey:
    raw = base64.b64decode(PUBLIC_KEY_B64)
    return Ed25519PublicKey.from_public_bytes(raw)


def validar_licenca(license_key: str) -> dict:
    """
    Verifica uma chave de licença. Retorna:
      {"valida": bool, "motivo": str, "cliente": str|None, "expira_em": int|None}
    """
    if not license_key or "." not in license_key:
        return {"valida": False, "motivo": "formato de licença inválido", "cliente": None, "expira_em": None}

    try:
        payload_b64, assinatura_b64 = license_key.split(".", 1)
        payload_bytes = base64.urlsafe_b64decode(payload_b64 + "==")
        assinatura = base64.urlsafe_b64decode(assinatura_b64 + "==")
    except Exception:
        return {"valida": False, "motivo": "não foi possível decodificar a licença", "cliente": None, "expira_em": None}

    public_key = _carregar_chave_publica()
    try:
        public_key.verify(assinatura, payload_bytes)
    except InvalidSignature:
        return {"valida": False, "motivo": "assinatura inválida - licença não reconhecida", "cliente": None, "expira_em": None}

    payload = json.loads(payload_bytes)
    expira_em = payload.get("expira_em")

    if expira_em is not None and time.time() > expira_em:
        return {
            "valida": False,
            "motivo": "licença expirada",
            "cliente": payload.get("cliente"),
            "expira_em": expira_em,
        }

    resultado = {
        "valida": True,
        "motivo": "licença válida",
        "cliente": payload.get("cliente"),
        "expira_em": expira_em,
    }

    if expira_em is not None:
        dias_restantes = (expira_em - time.time()) / 86400
        resultado["dias_restantes"] = round(dias_restantes, 1)
        resultado["aviso_expiracao"] = dias_restantes <= AVISO_EXPIRACAO_DIAS

    return resultado


def licenca_exigida() -> bool:
    return os.getenv("ZANE_EXIGIR_LICENCA", "").strip() == "1"


def verificar_licenca_do_ambiente() -> dict:
    """Lê LICENSE_KEY do .env e valida. Sem exigência de licença, sempre passa."""
    if not licenca_exigida():
        return {"valida": True, "exigida": False, "motivo": "licença não exigida", "cliente": None, "expira_em": None}
    license_key = os.getenv("LICENSE_KEY", "")
    return validar_licenca(license_key)
