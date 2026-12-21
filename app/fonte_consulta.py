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
import math
import os
import re

from app import config, fonte_filtro, fonte_online, fonte_zim, i18n

LIMITE_TEXTO = 300  # ~80 tokens: cada token novo custa tempo de leitura do modelo no processador

# Palavras comuns demais para provar que a resposta usou o trecho.
_COMUNS = {"tambem", "hoje", "voce", "muito", "muita", "muitos", "muitas", "durante", "tempo", "pode", "podem",
           "posso", "ajudar", "mais", "menos", "isso", "esse", "essa", "sobre", "entre", "ainda", "depois", "antes",
           "sempre", "nunca", "todo", "toda", "todos", "todas", "assim", "pois", "porque", "outro", "outra",
           "cada", "mesmo", "mesma", "algum", "alguma", "nada", "coisa", "coisas", "apenas", "sendo", "seja",
           "estado", "fazer", "feito", "grande", "maior", "parte", "forma", "pela", "pelo", "seus", "suas",
           "como", "onde", "quando", "qual", "quais", "tinha", "teve", "possui", "existe", "aqui", "agora",
           "pesquisar", "informacao", "informacoes", "resposta", "pergunta", "claro", "certo"}
_NAO_SEI = re.compile(r"\bnao (sei|tenho (essa |esta |a |uma )?(informac|certeza|como saber)|encontrei|consegui)"
                      r"|\bdesconhec|\bnao ha informac|\bnao e possivel saber")


def consultar(texto: str) -> list[dict]:
    fonte = config.get_setting("fonte_consulta", "modelo")
    if fonte == "modelo" or config.get_setting("pesquisa_web_ativa", "false") == "true":
        return []
    if not fonte_filtro.pergunta_consultavel(texto):
        return []
    termos = fonte_filtro.termos_de_busca(texto)
    achados = []
    if fonte == "wikipedia_offline":
        arquivo = config.get_setting("fonte_zim_arquivo", "")
        if not arquivo.endswith(".zim") or not os.path.isfile(arquivo):
            return []
        achados = fonte_zim.buscar(arquivo, termos)
    elif fonte == "wikipedia_online" and config.get_setting("fonte_online_aceita", "false") == "true":
        achados = fonte_online.buscar(termos)
    # Só o melhor trecho relevante: é o único que vai ao modelo (bloco_contexto) e,
    # portanto, o único que pode virar a linha "Segundo a Wikipédia".
    return [t for t in achados if _relevante(t, texto, termos)][:1]


def _relevante(trecho: dict, pergunta: str, termos: str) -> bool:
    """O trecho fala do que a pergunta pergunta? Os nomes próprios da pergunta precisam
    estar no título ou no texto; sem nomes, pelo menos metade das palavras de busca.
    Evita entregar ao modelo o artigo "Tavares" para "Quem foi Marcos Albuquerque Tavares?"."""
    texto = set(re.findall(r"\w+", fonte_filtro._normalizar(trecho["titulo"] + " " + trecho["texto"])))
    primeira = (re.findall(r"\w+", pergunta) or [""])[0]
    palavras = termos.split()
    nomes = [p for p in palavras if p[:1].isupper() and p != primeira]
    if nomes:
        return all(fonte_filtro._normalizar(n) in texto for n in nomes)
    comuns = [p for p in palavras if fonte_filtro._normalizar(p) in texto]
    return len(comuns) >= max(1, math.ceil(len(palavras) / 2))


def bloco_contexto(trechos: list[dict], pergunta: str) -> str:
    """Só o melhor trecho e, dele, só as frases com as palavras da pergunta (até 2, ≤ LIMITE_TEXTO).
    A instrução de como usar o trecho fica no system (fixo, no cache do Ollama), não aqui."""
    if not trechos:
        return ""
    trecho = trechos[0]
    return f"{i18n.t('fonte_contexto_label')}:\n[{trecho['titulo']}]\n{_frases_relevantes(trecho['texto'], pergunta)}"


def _frases_relevantes(texto: str, pergunta: str) -> str:
    frases = [f for f in re.split(r"(?<=[.!?])\s+", texto.strip()) if f]
    da_pergunta = _palavras_significativas(pergunta)
    pontos = [len(_palavras_significativas(f) & da_pergunta) for f in frases]
    if any(pontos):
        melhores = sorted(range(len(frases)), key=lambda i: -pontos[i])[:2]
        escolhidas = [frases[i] for i in sorted(melhores) if pontos[i]]
    else:
        escolhidas = frases[:2]
    resultado = " ".join(escolhidas)
    if len(resultado) > LIMITE_TEXTO:
        resultado = resultado[:LIMITE_TEXTO - 1].rsplit(" ", 1)[0] + "…"
    return resultado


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
    return {p for p in re.findall(r"\w+", norm) if len(p) >= 4 and p not in fonte_filtro._VAZIAS and p not in _COMUNS}


def _nomes_proprios(texto: str) -> set[str]:
    """Palavras com maiúscula no meio da frase (Camberra, Machado), sem acento e minúsculas."""
    return {fonte_filtro._normalizar(p) for p in re.findall(r"(?<=[^.!?\s]\s)[A-ZÀ-Ý]\w{2,}", texto)}


def fonte_usada(resposta: str, pergunta: str, trechos: list[dict]) -> dict | None:
    """O trecho cuja contribuição aparece na resposta: palavras dele (≥ 4 letras, não
    comuns) que estão na resposta e não estavam na pergunta — pelo menos 2, ou 1 se for
    nome próprio do trecho. Nunca num "não sei". Vence o trecho com mais palavras."""
    if not trechos or not resposta or _NAO_SEI.search(fonte_filtro._normalizar(resposta)):
        return None
    da_resposta = _palavras_significativas(resposta) - _palavras_significativas(pergunta)
    melhor, melhor_qtd = None, 0
    for trecho in trechos:
        comuns = da_resposta & _palavras_significativas(trecho["titulo"] + " " + trecho["texto"])
        if len(comuns) < 2 and not comuns & _nomes_proprios(trecho["texto"]):
            continue
        if len(comuns) > melhor_qtd:
            melhor, melhor_qtd = trecho, len(comuns)
    if melhor is None:
        return None
    return {"titulo": melhor["titulo"], "url": melhor["url"], "tipo": melhor["tipo"]}
