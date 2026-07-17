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
