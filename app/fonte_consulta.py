"""
Fonte de consulta: busca na fonte escolhida antes de o modelo responder e
diz se a resposta usou o que foi achado.

- consultar(): trechos da Wikipédia (offline ou online) para uma pergunta de
  conhecimento geral; [] quando a fonte é "só o modelo", a pesquisa web está
  ligada, a pergunta não é consultável (fonte_filtro) ou nada foi achado.
- bloco_contexto(): o texto que entra na mensagem ao modelo (nunca no system,
  para o Ollama reaproveitar o prefixo).
- fonte_usada(): a fonte que vai para a linha "Segundo a Wikipédia", ou None
  quando a resposta não usou o trecho.

Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md
"""
import os
import re

from app import config, fonte_filtro, fonte_online, fonte_zim, i18n

LIMITE_TEXTO = 1500


def consultar(texto: str) -> list[dict]:
    fonte = config.get_setting("fonte_consulta", "modelo")
    if fonte == "modelo" or config.get_setting("pesquisa_web_ativa", "false") == "true":
        return []
    if not fonte_filtro.pergunta_consultavel(texto):
        return []
    termos = fonte_filtro.termos_de_busca(texto)
    if fonte == "wikipedia_offline":
        arquivo = config.get_setting("fonte_zim_arquivo", "")
        if not arquivo.endswith(".zim") or not os.path.isfile(arquivo):
            return []
        return fonte_zim.buscar(arquivo, termos)
    if fonte == "wikipedia_online" and config.get_setting("fonte_online_aceita", "false") == "true":
        return fonte_online.buscar(termos)
    return []


def bloco_contexto(trechos: list[dict]) -> str:
    if not trechos:
        return ""
    partes, sobra = [], LIMITE_TEXTO
    for trecho in trechos:
        if sobra <= 0:
            break
        texto = trecho["texto"]
        if len(texto) > sobra:
            texto = texto[:sobra].rsplit(" ", 1)[0] + "…"
        sobra -= len(texto)
        partes.append(f"[{trecho['titulo']}]\n{texto}")
    return f"{i18n.t('fonte_contexto_label')}:\n{i18n.t('fonte_instrucao')}\n\n" + "\n\n".join(partes)


def para_memoria(fonte: dict | None) -> dict:
    """Metadados planos para a memória vetorial (o Chroma só aceita valores simples)."""
    if not fonte:
        return {}
    return {"fonte_titulo": fonte["titulo"], "fonte_url": fonte["url"], "fonte_tipo": fonte["tipo"]}


def da_memoria(metadata: dict) -> dict | None:
    """O inverso de para_memoria: a fonte guardada com uma memória, ou None."""
    if not metadata.get("fonte_titulo"):
        return None
    return {"titulo": metadata["fonte_titulo"], "url": metadata.get("fonte_url", ""),
            "tipo": metadata.get("fonte_tipo", "")}


def _palavras_significativas(texto: str) -> set[str]:
    norm = fonte_filtro._normalizar(texto)
    return {p for p in re.findall(r"\w+", norm) if len(p) >= 4 and p not in fonte_filtro._VAZIAS}


def fonte_usada(resposta: str, pergunta: str, trechos: list[dict]) -> dict | None:
    """O trecho cuja contribuição aparece na resposta: palavras dele (≥ 4 letras) que
    estão na resposta e não estavam na pergunta. Vence o que tiver mais."""
    if not trechos or not resposta:
        return None
    da_resposta = _palavras_significativas(resposta) - _palavras_significativas(pergunta)
    melhor, melhor_qtd = None, 0
    for trecho in trechos:
        qtd = len(da_resposta & _palavras_significativas(trecho["texto"]))
        if qtd > melhor_qtd:
            melhor, melhor_qtd = trecho, qtd
    if melhor is None:
        return None
    return {"titulo": melhor["titulo"], "url": melhor["url"], "tipo": melhor["tipo"]}
