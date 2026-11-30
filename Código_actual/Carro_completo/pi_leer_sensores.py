"""Fase 2: ver en vivo lo que mandan los sensores.

    python3 pi_leer_sensores.py            # muestra crudos (y 0..1 si ya hay calibración)
    python3 pi_leer_sensores.py --simulado # prueba en la PC sin carro

Listo cuando: al mover el carro a mano sobre la línea los valores cambian
de forma estable y sin saltos raros, y llegan ~20 lecturas por segundo.
"""
import argparse
import time

import config_carro as C
from comun import Percepcion
from pi_hardware import Calibracion, abrir_esp


def barra(v, ancho=20):
    n = int(round(v * ancho))
    return "#" * n + "." * (ancho - n)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--simulado", action="store_true")
    a = p.parse_args()

    esp = abrir_esp(a.simulado, tiempo_real=True) if a.simulado else abrir_esp()
    try:
        cal = esp.calibracion() if a.simulado else Calibracion.cargar()
    except RuntimeError:
        cal = None
        print("(Sin calibración todavía: solo muestro valores crudos)")
    if a.simulado:                       # que el carro simulado avance para ver cambios
        esp.enviar(1, 0)
    print(f"Leyendo de {esp.puerto}. Ctrl+C para salir.\n")
    perc = Percepcion(); t0 = time.time(); n = 0; hz = 0.0
    try:
        while True:
            crudo = esp.esperar_lectura(timeout=2.0)
            if crudo is None:
                if a.simulado:
                    print("\n(simulador: el carro se salió de la pista, fin de la prueba)")
                    break
                print("\n¡No llegan lecturas del ESP! Revisa cable, baudios y que el programa esté cargado.")
                continue
            n += 1
            if time.time() - t0 >= 1.0:
                hz = n / (time.time() - t0); t0 = time.time(); n = 0
            txt = f"crudo izq {crudo[0]:5d}  der {crudo[1]:5d}"
            if cal:
                l, r = cal.normalizar(crudo)
                perc.actualizar(l, r, perc.last_a)
                txt += (f" | izq {l:.2f} {barra(l)}  der {r:.2f} {barra(r)} | error {perc.e:+.2f}"
                        f"{'  LÍNEA PERDIDA' if perc.is_lost else ''}")
            print(f"\r{txt}  {hz:4.1f} Hz   ", end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        esp.cerrar()


if __name__ == "__main__":
    main()
