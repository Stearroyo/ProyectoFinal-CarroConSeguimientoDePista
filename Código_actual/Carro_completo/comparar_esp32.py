"""Comprueba que el conductor predictivo del ESP32 (carrito_solo.ino) decide IGUAL que el de Python.

    py comparar_esp32.py COM3

Corre pistas del simulador con el conductor de Python y, en cada paso, le manda al ESP32 las mismas
lecturas de los sensores ("X,izq,der"). El ESP32 responde qué acción elegiría, sin mover los motores.
Al final dice cuántos pasos coinciden. Cerrar antes el Monitor Serie de Arduino (ocupa el puerto).
"""
import sys
import time

import serial

import conductor_predictivo as CP
from simulador import Env

puerto = sys.argv[1] if len(sys.argv) > 1 else "COM3"
s = serial.Serial(puerto, 115200, timeout=1)
time.sleep(2.5)                      # el ESP se reinicia al abrir el puerto
s.reset_input_buffer()


def preguntar(texto):
    s.write((texto + "\n").encode())
    while True:
        linea = s.readline().decode("ascii", "ignore").strip()
        if not linea:
            raise RuntimeError(f"El ESP32 no respondió a {texto!r}. ¿Tiene cargado carrito_solo.ino?")
        if "rst:" in linea or "ets Jul" in linea or "CARRITO SOLO" in linea:
            raise RuntimeError(f"El ESP32 SE REINICIO en medio de la prueba ({linea[:60]}). "
                               "No es el programa: es la alimentacion o un cable.")
        if linea.startswith("A,"):
            return linea


total = iguales = 0
for pista, semilla in (("foto", 1), ("foto", 2), ("esquinas", 3), ("mixta", 4), ("curvas", 5)):
    env = Env(semilla, pista=pista)
    env.reset()
    pol = CP.crear("predictivo")      # mismos parámetros que el ESP32
    preguntar("X,R")
    done = False; pasos = 0; distintos = []
    while not done and pasos < 1500:
        l, r = env.perc.l, env.perc.r
        a_py = pol(env.perc)
        resp = preguntar(f"X,{l:.6f},{r:.6f}").split(",")
        a_esp = int(resp[1])
        total += 1; pasos += 1
        if a_esp == a_py:
            iguales += 1
        elif len(distintos) < 5:
            distintos.append((pasos, round(l, 3), round(r, 3), a_py, a_esp, resp[2]))
        _, _, done, _ = env.step(a_py)
    print(f"pista {pista} {semilla}: {pasos} pasos, distintos: {len(distintos)}"
          + (f"  primeros: {distintos}" if distintos else ""))
    if distintos:
        break                         # tras la primera diferencia los estados ya no coinciden
s.close()
print(f"\nCoinciden {iguales} de {total} pasos ({100 * iguales / max(1, total):.1f} %).")
