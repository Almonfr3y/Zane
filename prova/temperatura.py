"""Temperatura da CPU, para a prova pausar quando o notebook esquenta demais."""
import os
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


def esperar_esfriar(ler=ler, dormir=time.sleep, limite: float = 80.0, tolerancia_s: float = 60,
                    intervalo_s: float = 15) -> float:
    """Se a CPU passar de `limite` por mais de `tolerancia_s`, espera até voltar abaixo.

    Devolve os segundos de pausa além da tolerância (0 quando não precisou pausar).
    """
    acima = 0.0
    while True:
        temperatura = ler()
        if temperatura is None or temperatura < limite:
            return max(0.0, acima - tolerancia_s)
        dormir(intervalo_s)
        acima += intervalo_s
