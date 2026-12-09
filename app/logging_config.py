"""
Logging estruturado do Zane (observabilidade básica).

Escreve logs em arquivo (formato JSON, um por linha, fácil de filtrar com
jq/grep) com rotação automática para não crescer indefinidamente, além de
mandar para o console (capturado pelo Electron em data/logs/electron-backend.log
no app desktop).

Outros módulos usam logging.getLogger(__name__) normalmente - essa
configuração é aplicada uma vez, no root logger, no startup do servidor.
"""
import json
import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.getenv("ZANE_LOG_DIR", "./data/logs")
LOG_FILE = os.path.join(LOG_DIR, "zane.log")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    formato = JsonFormatter()

    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formato)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formato)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # Evita handlers duplicados se setup_logging() for chamado mais de uma vez (ex: --reload)
    root.handlers = [file_handler, console_handler]


class FiltroCallbackGoogle(logging.Filter):
    """
    O callback do OAuth recebe `code` e `state` na query string, e o access
    log do uvicorn imprime o caminho com a query. Este filtro tira a query
    dos registros de /google/callback; os outros caminhos ficam intactos.
    """

    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            if args[2].startswith("/google/callback"):
                record.args = args[:2] + (args[2].split("?", 1)[0],) + args[3:]
        return True


def instalar_filtro_callback_google():
    """Idempotente; vale para qualquer forma de iniciar o uvicorn."""
    alvo = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, FiltroCallbackGoogle) for f in alvo.filters):
        alvo.addFilter(FiltroCallbackGoogle())
