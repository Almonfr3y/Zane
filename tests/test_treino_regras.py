"""Trava do roteador: só vira ação o que o pedido sustenta."""
from datetime import date

import pytest

from treino.regras import conferir

HOJE = date(2026, 12, 28)


@pytest.mark.parametrize("resposta, pedido, certo", [
    ("evento: Dentista", "marca dentista sexta às 10h", "evento: Dentista"),
    ("evento: Dentista", "dentista pode receitar antibiótico?", "conversa"),
    ("evento: Comprar raça", "comprar ração amanhã às 18h", "conversa"),
    ("escrever", "manda e-mail pra ana@teste.com dizendo oi", "escrever"),
    ("escrever", "escreve uma mensagem de aniversário bonita", "conversa"),
    ("desmarcar: Pilates", "cancela o pilates", "desmarcar: Pilates"),
    ("emails", "tem e-mail novo?", "emails"),
    ("12 × 12 = 144", "quanto é 12 vezes 12?", "conversa"),
])
def test_conferir(resposta, pedido, certo):
    assert conferir(resposta, pedido, HOJE) == certo
