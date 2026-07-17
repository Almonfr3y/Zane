"""
Pesquisa na web e síntese de múltiplas fontes.

Permite que o Zane busque informação atualizada na internet, compare o
que diferentes fontes dizem entre si, e produza uma resposta final com
uma estimativa de confiança - em vez de aceitar cegamente a primeira
fonte que encontrar (ou só o que a IA externa "lembra" do treinamento).

Usa a API de busca da Tavily (pensada para agentes de IA, já devolve
conteúdo limpo, sem precisar fazer scraping). Para trocar de provedor
(Brave Search, SerpAPI, Bing), basta reescrever buscar_na_web() - o resto
do pipeline não muda.
"""
import os
import json
import requests
from app import external_ai, i18n

TAVILY_URL = "https://api.tavily.com/search"


def buscar_na_web(query: str, max_resultados: int = 5) -> list[dict]:
    """Busca na web e retorna uma lista de fontes (título, url, trecho de conteúdo)."""
    api_key = os.getenv("SEARCH_API_KEY")
    if not api_key:
        raise RuntimeError(
            "SEARCH_API_KEY não configurada no .env - necessária para pesquisa na web."
        )

    resposta = requests.post(
        TAVILY_URL,
        json={
            "api_key": api_key,
            "query": query,
            "max_results": max_resultados,
            "include_answer": False,
        },
        timeout=15,
    )
    resposta.raise_for_status()
    dados = resposta.json()

    resultados = []
    for item in dados.get("results", []):
        resultados.append({
            "titulo": item.get("title", ""),
            "url": item.get("url", ""),
            "trecho": (item.get("content") or "")[:600],
        })
    return resultados


def pesquisar_e_concluir(pergunta: str, max_resultados: int = 5) -> dict:
    """
    Pipeline completo: busca na web, manda as fontes para a IA externa
    avaliar e sintetizar, e retorna uma conclusão com nível de confiança
    e a lista de fontes usadas (para auditoria/transparência).
    """
    fontes = buscar_na_web(pergunta, max_resultados=max_resultados)

    if not fontes:
        return {
            "resposta": None,
            "confianca": "baixa",
            "fontes_concordam": False,
            "observacao": i18n.t("pesquisa_nenhum_resultado"),
            "fontes": [],
        }

    bloco_fontes = "\n\n".join(
        f"{i18n.t('pesquisa_fonte_label')} {i+1}: {f['titulo']}\nURL: {f['url']}\n{i18n.t('pesquisa_trecho_label')}: {f['trecho']}"
        for i, f in enumerate(fontes)
    )
    prompt = f"{i18n.t('pesquisa_pergunta_label')}: {pergunta}\n\n{i18n.t('pesquisa_fontes_label')}:\n\n{bloco_fontes}"

    resposta_bruta = external_ai.ask_external_ai(prompt, system=i18n.t("pesquisa_system_prompt"))

    try:
        resultado = json.loads(resposta_bruta)
    except json.JSONDecodeError:
        resultado = {
            "resposta": resposta_bruta,
            "confianca": "media",
            "fontes_concordam": None,
            "observacao": i18n.t("pesquisa_erro_parsing"),
        }

    resultado["fontes"] = fontes
    return resultado
