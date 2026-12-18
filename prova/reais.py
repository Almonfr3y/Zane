"""Pedidos reais do Miguel, lidos do Zane instalado só para a prova.

O banco é aberto só para leitura e os textos nunca saem da memória do
processo: o relatório recebe apenas a contagem de acertos.
"""
import os
import sqlite3

ESPERA_POR_FERRAMENTA = {
    "criar_evento": {"acao_tipo": "criar_evento"},
    # desmarcar_evento fica de fora: a agenda da prova é falsa e nunca teria o evento real.
    "escrever_email": {"acao_tipo": "enviar_email"},
    "ver_resumo_emails": {"source": "resumo_emails"},
}


def carregar(caminho: str) -> list[dict]:
    if not os.path.isfile(caminho):
        return []
    try:
        # "immutable" não escreve nada na pasta do Zane instalado (nem o -shm, que o mode=ro
        # atualiza). Custo: pedidos ainda só no -wal, sem checkpoint, ficam de fora desta rodada.
        conn = sqlite3.connect(f"file:{caminho}?immutable=1", uri=True)
        try:
            linhas = conn.execute(
                "SELECT texto_usuario, ferramenta FROM registro_treino "
                "WHERE valido = 1 AND desfecho IN ('confirmado', 'executado') ORDER BY id").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    return [{"pedido": texto, "espera": dict(ESPERA_POR_FERRAMENTA[ferramenta])}
            for texto, ferramenta in linhas if ferramenta in ESPERA_POR_FERRAMENTA]
