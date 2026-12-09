"""
Gravação de variáveis no arquivo .env.

Usado pelo primeiro start (API_KEY), pela tela de boas-vindas
(ANTHROPIC_API_KEY) e pelas credenciais do Gmail e do Google.
"""
import os
import re


def gravar(nome: str, valor: str, caminho: str) -> None:
    """Troca a linha NOME= do .env (ou acrescenta no fim) e atualiza os.environ."""
    # Quebra de linha no valor permitiria injetar outras variáveis no arquivo.
    if "\n" in valor or "\r" in valor:
        raise ValueError("O valor não pode ter quebra de linha.")
    conteudo = open(caminho).read() if os.path.exists(caminho) else ""
    # Âncora no começo da linha: sem ela, "API_KEY=" casava dentro de
    # "ANTHROPIC_API_KEY=" e o valor ia parar na variável errada.
    padrao = rf"(?m)^{re.escape(nome)}=.*$"
    if re.search(padrao, conteudo):
        conteudo = re.sub(padrao, lambda _m: f"{nome}={valor}", conteudo, count=1)
    else:
        conteudo += f"\n{nome}={valor}\n"
    open(caminho, "w").write(conteudo)
    os.environ[nome] = valor
