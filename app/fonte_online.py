"""
Busca na Wikipédia online: API pública da Wikipédia em português, sem chave.

Só as palavras de busca saem do computador (nunca a pergunta inteira); o
filtro de app/fonte_filtro.py já tirou antes os pedidos de agenda, e-mail e
perguntas pessoais. Sem internet ou com a Wikipédia lenta, devolve nada e o
Zane responde sem fonte.

Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md
"""
import concurrent.futures
import logging
import time
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)

URL_BUSCA = "https://pt.wikipedia.org/w/rest.php/v1/search/page"
URL_RESUMO = "https://pt.wikipedia.org/api/rest_v1/page/summary/"
URL_ARTIGO = "https://pt.wikipedia.org/wiki/"
# Sem nome nem e-mail de ninguém (pedido da política da Wikimedia é um contato do software).
AGENTE = "Zane/1 (assistente local; https://github.com/Almonfr3y/Zane)"
TEMPO_TOTAL_S = 4.0
# O timeout do requests não cobre o DNS nem resposta lenta aos pouquinhos: a busca roda
# numa thread e quem pergunta espera no máximo TEMPO_TOTAL_S (a thread atrasada é abandonada).
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="wikipedia-online")


def buscar(termos: str, n: int = 2) -> list[dict]:
    """Até n trechos {titulo, texto, url, tipo="online"}; [] sem internet, com erro, sem resultado
    ou depois de TEMPO_TOTAL_S."""
    if not termos.strip():
        return []
    tarefa = _executor.submit(_buscar, termos, n, TEMPO_TOTAL_S)
    try:
        return tarefa.result(timeout=TEMPO_TOTAL_S)
    except concurrent.futures.TimeoutError:
        logger.info("Wikipédia online demorou demais; seguindo sem fonte.")
        return []


def _buscar(termos: str, n: int, tempo_total: float) -> list[dict]:
    prazo = time.monotonic() + tempo_total
    cabecalho = {"User-Agent": AGENTE}

    def restante() -> float:
        return max(0.1, prazo - time.monotonic())

    trechos = []
    try:
        busca = requests.get(URL_BUSCA, params={"q": termos, "limit": n}, headers=cabecalho, timeout=restante())
        busca.raise_for_status()
        for pagina in busca.json().get("pages", [])[:n]:
            if time.monotonic() >= prazo:
                break
            chave = pagina["key"]
            resumo = requests.get(URL_RESUMO + quote(chave, safe=""), headers=cabecalho, timeout=restante())
            resumo.raise_for_status()
            texto = (resumo.json().get("extract") or "").strip()
            if texto:
                trechos.append({"titulo": pagina.get("title") or chave, "texto": texto,
                                "url": URL_ARTIGO + quote(chave, safe=""), "tipo": "online"})
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.info(f"Wikipédia online indisponível agora: {type(e).__name__}")
    return trechos
