"""
Camada de voz do Zane.

STT: Whisper (openai-whisper), rodando 100% local no seu servidor.
     O modelo é baixado uma vez e fica em cache (~75MB para 'tiny',
     ~150MB para 'base'). Configurável via WHISPER_MODEL no .env.

TTS: delegada ao navegador via Web Speech API — zero dependência de
     servidor, funciona em Chrome/Edge/Safari sem instalar nada extra.
     A resposta é devolvida como texto e o painel web fala em voz alta.

Dependências do servidor: pip install openai-whisper
Dependências de sistema: ffmpeg (para converter formatos de áudio)
  - Linux: sudo apt install ffmpeg
  - Mac: brew install ffmpeg
  - Windows: https://ffmpeg.org/download.html
"""
import os
import tempfile
import logging

logger = logging.getLogger("zane.voice")

_modelo_whisper = None
_whisper_disponivel = None


def _verificar_whisper() -> bool:
    global _whisper_disponivel
    if _whisper_disponivel is None:
        try:
            import whisper  # noqa: F401
            _whisper_disponivel = True
        except ImportError:
            _whisper_disponivel = False
            logger.warning(
                "openai-whisper não instalado. Comandos de voz não funcionarão. "
                "Instale com: pip install openai-whisper"
            )
    return _whisper_disponivel


def _carregar_modelo():
    """Carrega o modelo Whisper (lazy loading — só na primeira chamada)."""
    global _modelo_whisper
    if _modelo_whisper is None:
        if not _verificar_whisper():
            raise RuntimeError(
                "openai-whisper não está instalado. "
                "Instale com: pip install openai-whisper"
            )
        import whisper
        tamanho = os.getenv("WHISPER_MODEL", "base")
        logger.info(f"Carregando modelo Whisper '{tamanho}' (pode demorar na primeira vez)...")
        _modelo_whisper = whisper.load_model(tamanho)
        logger.info(f"Modelo Whisper '{tamanho}' carregado.")
    return _modelo_whisper


def transcribe_audio(audio_bytes: bytes, filename: str = "audio.webm") -> str:
    """
    Transcreve áudio (bytes) para texto usando Whisper local.
    Aceita qualquer formato que o ffmpeg suporte: webm, mp4, wav, mp3, ogg, etc.
    """
    modelo = _carregar_modelo()

    sufixo = os.path.splitext(filename)[-1] or ".webm"
    with tempfile.NamedTemporaryFile(suffix=sufixo, delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        idioma = _idioma_para_whisper()
        resultado = modelo.transcribe(
            tmp_path,
            language=idioma,
            fp16=False,  # fp16=False evita aviso em CPU; GPU usa automaticamente
        )
        texto = resultado["text"].strip()
        logger.info(f"Transcrição Whisper (idioma={idioma}): {texto[:80]!r}")
        return texto
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _idioma_para_whisper() -> str | None:
    """
    Mapeia a configuração 'idioma' do Zane para o código de idioma do Whisper.
    None = detecção automática pelo Whisper (mais lento mas versátil).
    """
    try:
        from app import config
        idioma = config.get_setting("idioma", "pt-BR")
        mapa = {
            "pt-BR": "pt", "pt": "pt",
            "en": "en", "en-US": "en",
        }
        return mapa.get(idioma, None)
    except Exception:
        return None


def whisper_disponivel() -> bool:
    """Verifica se o Whisper está instalado e pronto para usar."""
    return _verificar_whisper()


def modelo_configurado() -> str:
    """Retorna o nome do modelo Whisper configurado."""
    return os.getenv("WHISPER_MODEL", "base")
