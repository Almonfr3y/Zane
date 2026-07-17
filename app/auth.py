"""
Autenticação local da API do Zane.

Isso é diferente da licença (que autoriza o USO do software). Esta camada
protege a instância na rede onde ela está rodando - sem isso, qualquer
dispositivo na mesma rede Wi-Fi/LAN do servidor conseguiria ler configs,
memória e mandar comandos pro Zane de outra pessoa.

A API key é definida pelo dono da instância no .env (API_KEY) e deve ser
enviada em todo request no header 'X-API-Key'.
"""
import os
import secrets
from fastapi import Header, HTTPException


def gerar_api_key_aleatoria() -> str:
    """Usado na primeira execução, se nenhuma API_KEY foi definida no .env."""
    return secrets.token_urlsafe(32)


async def exigir_api_key(x_api_key: str = Header(default="")):
    """
    Dependency do FastAPI - adicione a qualquer endpoint que deva exigir
    autenticação local: `@app.post(..., dependencies=[Depends(exigir_api_key)])`.
    """
    chave_configurada = os.getenv("API_KEY", "")
    if not chave_configurada:
        raise HTTPException(
            status_code=500,
            detail="API_KEY não configurada no .env do servidor. Defina uma antes de expor a API.",
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, chave_configurada):
        raise HTTPException(status_code=401, detail="API key inválida ou ausente (header X-API-Key).")
