"""
Limite de uso (rate limiting) da API do Zane.

Protege a instância contra abuso - principalmente contra alguém tentando
adivinhar a API_KEY por força bruta, ou sobrecarregar o servidor com
requisições demais. Roda 100% em memória, por instância (não precisa de
Redis nem de nenhum serviço externo) - adequado para o modelo "uma
instância por cliente" do produto.

Janela deslizante simples: para cada IP de origem, guarda os horários das
últimas requisições e descarta as antigas. Se exceder o limite dentro da
janela, bloqueia com 429.
"""
import os
import time
from collections import defaultdict, deque

_historico: dict[str, deque] = defaultdict(deque)


def _limite_por_minuto() -> int:
    return int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))


def permitido(chave_cliente: str) -> bool:
    """
    Registra a tentativa atual e diz se ela está dentro do limite.
    chave_cliente normalmente é o IP de origem da requisição.
    """
    limite = _limite_por_minuto()
    agora = time.time()
    janela = 60.0

    fila = _historico[chave_cliente]
    while fila and agora - fila[0] > janela:
        fila.popleft()

    if len(fila) >= limite:
        return False

    fila.append(agora)
    return True


def status(chave_cliente: str) -> dict:
    limite = _limite_por_minuto()
    fila = _historico.get(chave_cliente, deque())
    return {"usados_na_janela": len(fila), "limite_por_minuto": limite}
