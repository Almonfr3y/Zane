"""
Escreve o rascunho de um e-mail com o modelo local.

É uma chamada à parte, com instrução própria: escrevendo dentro da chamada de
ferramenta, com a data e o resto do chat no contexto, o modelo de 3B inventava
horários e mudava o sentido do pedido.
"""
import re

from app import ferramentas, i18n, ia_local, self_improvement

ESQUEMA = {
    "type": "object",
    "properties": {"assunto": {"type": "string"}, "corpo": {"type": "string"}},
    "required": ["assunto", "corpo"],
}
OPCOES = {"temperature": 0.2, "num_predict": 1024, "num_ctx": 8192}

# "[Seu nome]" no lugar da assinatura: o modelo local insiste em escrever.
_RE_ASSINATURA_VAZIA = re.compile(
    r"\[\s*(?:o\s+)?(?:(?:seu|meu)\s+nome|nome|(?:your|my)\s+name|name)[^\]\n]*\]", re.IGNORECASE)


def _precisa_das_anteriores(texto: str) -> bool:
    """O pedido não se explica sozinho: só o endereço, sem endereço, ou "responde isso pra ele"."""
    if not ferramentas.enderecos_em(texto):
        return True
    resto = ferramentas.RE_ENDERECO.sub(" ", texto)
    return len(re.findall(r"\w+", resto)) < 4 or self_improvement.depende_da_anterior(texto)


def escrever(texto: str, anteriores: list[str]) -> dict:
    """Devolve {"assunto", "corpo"}. Levanta ia_local.ErroMotorIA se o modelo falhar."""
    pedido = "\n".join([*anteriores[-3:], texto]) if _precisa_das_anteriores(texto) else texto
    exemplos = []
    for n in ("1", "2"):
        exemplos.append({"role": "user", "content": i18n.t(f"redator_exemplo_{n}_pedido")})
        exemplos.append({"role": "assistant", "content": i18n.t(f"redator_exemplo_{n}_resposta")})
    rascunho = ia_local.perguntar_json(pedido, i18n.t("redator_system"), ESQUEMA, OPCOES, exemplos)
    corpo = str(rascunho.get("corpo") or "")
    return {"assunto": str(rascunho.get("assunto") or ""), "corpo": _RE_ASSINATURA_VAZIA.sub("", corpo).strip()}
