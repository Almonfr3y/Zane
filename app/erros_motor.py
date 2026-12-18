"""Erros comuns a todos os motores de IA (Ollama, compatível com OpenAI e Claude)."""


class ErroMotorIA(Exception):
    """Falha do motor de IA. As subclasses dizem o que o usuário deve fazer."""


class MotorIndisponivel(ErroMotorIA):
    """O servidor do motor não responde (Ollama parado, servidor local fechado, sem internet para o Claude)."""


class ModeloNaoBaixado(ErroMotorIA):
    """O motor está no ar, mas o modelo configurado não existe nele (ainda não foi baixado)."""


class RespostaVazia(ErroMotorIA):
    """O modelo não escreveu nada nem chamou ferramenta. Acontece às vezes com o 3B; repetir costuma resolver."""


class TempoEsgotado(ErroMotorIA):
    """O modelo demorou mais que o limite para responder."""


class ChaveInvalida(ErroMotorIA):
    """O motor recusou a chave de API (401/403)."""
