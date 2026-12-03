"""
Hora atual em UTC, no mesmo formato que o Zane sempre gravou no banco.

Substitui datetime.utcnow(), que está obsoleto desde o Python 3.12. O valor
continua "ingênuo" (sem fuso), porque as datas já gravadas são comparadas
como texto ISO e subtraídas de datetimes sem fuso: misturar os dois formatos
quebraria essas comparações.
"""
from datetime import datetime, timezone


def agora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
