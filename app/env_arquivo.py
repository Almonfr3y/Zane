"""
Gravação de variáveis no arquivo .env.

Usado pelo primeiro start (API_KEY), pela tela de boas-vindas
(ANTHROPIC_API_KEY) e pelas credenciais do Gmail e do Google.
"""
import os
import re
import secrets


def gravar(nome: str, valor: str, caminho: str) -> None:
    """Troca a linha NOME= do .env (ou acrescenta no fim) e atualiza os.environ."""
    # Quebra de linha no valor permitiria injetar outras variáveis no arquivo.
    if "\n" in valor or "\r" in valor:
        raise ValueError("O valor não pode ter quebra de linha.")
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as f:
            conteudo = f.read()
    else:
        conteudo = ""
    # Âncora no começo da linha: sem ela, "API_KEY=" casava dentro de
    # "ANTHROPIC_API_KEY=" e o valor ia parar na variável errada.
    padrao = rf"(?m)^{re.escape(nome)}=.*$"
    if re.search(padrao, conteudo):
        conteudo = re.sub(padrao, lambda _m: f"{nome}={valor}", conteudo, count=1)
    else:
        conteudo += f"\n{nome}={valor}\n"
    _gravar_atomico(caminho, conteudo)
    os.environ[nome] = valor


def _gravar_atomico(caminho: str, conteudo: str) -> None:
    """Temporário no mesmo diretório com 0o600 desde a criação, depois os.replace."""
    pasta = os.path.dirname(os.path.abspath(caminho))
    tmp = os.path.join(pasta, f".{os.path.basename(caminho)}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(conteudo)
        os.chmod(tmp, 0o600)
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.chmod(caminho, 0o600)
