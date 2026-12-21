"""Temperatura da CPU, para a prova pausar quando o notebook esquenta demais."""
import os
import threading
import time

PASTA_TERMICA = "/sys/class/thermal"
TIPOS_CPU = {"x86_pkg_temp", "TCPU"}


def ler(pasta: str = PASTA_TERMICA) -> float | None:
    """Maior temperatura (°C) entre as zonas da CPU, ou None se não houver sensor."""
    valores = []
    try:
        zonas = [z for z in os.listdir(pasta) if z.startswith("thermal_zone")]
    except OSError:
        return None
    for zona in zonas:
        try:
            with open(os.path.join(pasta, zona, "type")) as f:
                if f.read().strip() not in TIPOS_CPU:
                    continue
            with open(os.path.join(pasta, zona, "temp")) as f:
                valores.append(int(f.read().strip()) / 1000)
        except (OSError, ValueError):
            continue
    return max(valores) if valores else None


class Monitor:
    """Lê o sensor em segundo plano (a CPU esquenta durante a resposta do modelo, não entre itens).

    Fica `quente` quando a temperatura passa de `limite` por mais de `tolerancia_s`
    seguidos, e só volta ao normal quando cai abaixo do limite.
    """

    def __init__(self, ler=ler, limite: float = 80.0, tolerancia_s: float = 60, intervalo_s: float = 5):
        self._ler, self.limite, self.tolerancia_s, self.intervalo_s = ler, limite, tolerancia_s, intervalo_s
        self.quente = False
        self._acima_desde = None
        self._parar = threading.Event()
        self._thread = None

    def registrar(self, temperatura: float | None, instante: float) -> None:
        if temperatura is None or temperatura < self.limite:
            self._acima_desde = None
            self.quente = False
            return
        if self._acima_desde is None:
            self._acima_desde = instante
        if instante - self._acima_desde > self.tolerancia_s:
            self.quente = True

    def _rodar(self) -> None:
        while not self._parar.is_set():
            self.registrar(self._ler(), time.monotonic())
            self._parar.wait(self.intervalo_s)

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._rodar, daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=5)

    def esperar(self, dormir=time.sleep) -> float:
        """Antes de cada item: se estiver quente, espera esfriar. Devolve os segundos parados."""
        parado = 0.0
        while self.quente:
            dormir(self.intervalo_s)
            parado += self.intervalo_s
        return parado
