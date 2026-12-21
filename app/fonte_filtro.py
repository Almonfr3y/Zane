"""
Filtro da fonte de consulta: decide se uma pergunta pode ir à Wikipédia e
com quais palavras.

Ficam de fora, por palavras e sem chamar o modelo (o 3B não decide isso bem):
- pedidos de secretário (agenda, eventos, e-mail, datas e horas): no modo
  online nada disso pode sair do computador, e o trecho atrapalharia a
  escolha da ferramenta;
- perguntas pessoais ("meu nome", "eu te disse", "quem é você");
- contas e perguntas de língua sem assunto ("15 vezes 4", "plural de"): a
  busca acharia artigo sem relação e atrapalharia o que o modelo já acerta.

Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md
"""
import re
import unicodedata


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sem_acento if not unicodedata.combining(c))


def _palavras(texto: str) -> list[str]:
    return re.findall(r"[\w@.-]+", texto)


# Comparadas sem acento e em minúsculas, palavra inteira.
_SECRETARIO = {
    # agenda e eventos
    "marca", "marcar", "marcado", "marcada", "marque", "agenda", "agendar", "agende", "agendado",
    "coloca", "coloque", "poe", "anota", "anote", "cria", "crie", "lembra", "lembre", "lembrete",
    "desmarca", "desmarcar", "cancela", "cancelar", "cancele", "tira", "apaga", "apagar", "remove",
    "remover", "evento", "eventos", "compromisso", "compromissos", "reuniao", "consulta", "livre",
    "dentista", "medico", "academia", "aniversario", "aula", "jantar", "almoco", "churrasco",
    "encontro", "culto", "voo", "yoga", "cabeleireiro", "oftalmologista", "cardiologista",
    # e-mail
    "e-mail", "e-mails", "email", "emails", "gmail", "inbox", "mensagem", "mensagens", "manda",
    "mande", "mandar", "envia", "envie", "enviar", "escreve", "escreva", "escrever", "responde",
    "responda", "caixa",
    # datas relativas e dias
    "hoje", "amanha", "ontem", "semana", "segunda", "terca", "quarta", "quinta", "sexta", "sabado",
    "domingo", "meio-dia",
}
_PESSOAL = {"meu", "minha", "meus", "minhas", "me", "mim", "comigo", "eu", "te", "voce", "vc", "tu"}
_CONTA = {"vezes", "mais", "menos", "dividido", "elevado", "raiz", "media", "porcentagem", "porcento",
          "dobro", "metade", "triplo"}
_LINGUA = ("plural de", "singular de", "feminino de", "masculino de", "como se escreve", "se escreve com",
           "sinonimo de", "antonimo de", "conjuga", "ortografia", "como se fala", "se acentua")

_HORA = re.compile(r"\b\d{1,2}\s*(h|:)\s*\d{0,2}\b|\bas \d{1,2}\b|\bdaqui a\b|\ba que horas\b")
_EMAIL = re.compile(r"\S+@\S+\.\S+")

_VAZIAS = {
    "quem", "qual", "quais", "que", "o", "a", "os", "as", "e", "foi", "foram", "um", "uma", "uns", "umas",
    "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", "num", "numa", "por", "pelo", "pela",
    "para", "pra", "com", "como", "onde", "quando", "quanto", "quantos", "quantas", "ou", "isso",
    "isto", "aquilo", "esse", "essa", "este", "esta", "se", "ser", "sao", "era", "eram", "ha", "ao",
    "aos", "sobre", "diga", "fala", "explique", "explica", "sabe", "existe", "existem", "significa",
    "chama", "chamado", "chamada", "fica", "ficam", "the",
}


# Nomes que contêm palavras de agenda ("Segunda Guerra Mundial").
_EXPRESSOES_NEUTRAS = re.compile(r"\b(primeira|segunda) guerra\b")
_CITACAO = re.compile(r'"[^"]*"|“[^”]*”')


def pergunta_consultavel(texto: str) -> bool:
    """True se a pergunta pode ir à fonte de consulta (conhecimento geral)."""
    # Texto entre aspas é assunto, não pedido ("Minha terra tem palmeiras").
    norm = _EXPRESSOES_NEUTRAS.sub(" ", _normalizar(_CITACAO.sub(" ", texto)))
    palavras = set(_palavras(norm))
    if palavras & _SECRETARIO or palavras & _PESSOAL:
        return False
    if _HORA.search(norm) or _EMAIL.search(texto):
        return False
    if any(trecho in norm for trecho in _LINGUA):
        return False
    numeros = re.findall(r"\d+", norm)
    if len(numeros) >= 2 and (palavras & _CONTA or re.search(r"\d\s*[+*/=x^-]\s*\d", norm)):
        return False
    if numeros and (palavras & {"dobro", "metade", "triplo", "raiz", "porcentagem", "porcento"}
                    or "%" in norm or re.search(r"\bquanto (e|da)\b", norm)):
        return False
    if "media" in palavras:
        return False
    return bool(termos_de_busca(texto))


def termos_de_busca(texto: str) -> str:
    """A pergunta sem pontuação e sem palavras vazias, na grafia original ("" = não buscar)."""
    termos = [p.strip(".-") for p in re.findall(r"[\w-]+", texto)]
    return " ".join(p for p in termos if p and _normalizar(p) not in _VAZIAS)
