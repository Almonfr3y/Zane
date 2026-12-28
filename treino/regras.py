"""
Trava por código em cima do roteador: conversa não pode virar ação.

Na dúvida vira "conversa", que é o caminho de hoje (o modelo principal responde).
"""
from datetime import date

from app import busca_evento, ferramentas


def conferir(resposta: str, pedido: str, hoje: date) -> str:
    """A resposta do roteador, ou "conversa" se o pedido não sustenta a ação."""
    tipo, _, titulo = (p.strip() for p in resposta.partition(":"))
    if tipo not in ("evento", "desmarcar", "emails", "escrever", "agenda"):
        return "conversa"
    if tipo == "escrever" and not ferramentas.enderecos_em(pedido):
        return "conversa"
    if tipo == "evento" and not busca_evento.dias_no_texto(pedido, hoje, False, para_marcar=True):
        return "conversa"
    if tipo in ("evento", "desmarcar"):
        palavras = busca_evento.palavras(titulo)
        # Título com palavra que não está no pedido é invenção do modelo.
        if not palavras or not palavras <= busca_evento.palavras(pedido):
            return "conversa"
    return resposta
