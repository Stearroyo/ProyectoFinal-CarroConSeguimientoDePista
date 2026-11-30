"""Corre el diagnóstico de reinicios del ESP32 (carrito_solo.ino) y anota cada reinicio con su etapa.

    py diagnostico_reinicios.py COM3 d0      # solo la etapa "quieto" (motores apagados), 30 s
    py diagnostico_reinicios.py COM3 d       # las 4 etapas (2 min). ¡CARRO LEVANTADO!
    py diagnostico_reinicios.py COM3 d0 3    # repetir 3 veces

Etapas: 0 quieto, 1 solo dirección, 2 solo tracción, 3 todo junto. Cerrar antes el Monitor Serie.
"""
import re
import sys
import time

import serial

puerto = sys.argv[1] if len(sys.argv) > 1 else "COM3"
orden = sys.argv[2] if len(sys.argv) > 2 else "d0"
veces = int(sys.argv[3]) if len(sys.argv) > 3 else 1
duracion = (120 if orden == "d" else 30) + 5

s = serial.Serial(puerto, 115200, timeout=0.2)
time.sleep(2.5)
s.reset_input_buffer()
reinicios = []
for vez in range(1, veces + 1):
    print(f"--- vuelta {vez}: orden {orden} ---", flush=True)
    s.write((orden + "\n").encode())
    t0 = time.time(); etapa = "?"; latidos = 0; buf = ""
    while time.time() - t0 < duracion:
        buf += s.read(4000).decode("ascii", "ignore")
        while "\n" in buf:
            linea, buf = buf.split("\n", 1)
            linea = linea.strip()
            m = re.match(r"D,(\w+),(\d+)", linea)
            if m:
                etapa = m.group(1); latidos += 1
                continue
            if "Motivo del reinicio" in linea or "SE REINICIO" in linea or "rst:" in linea or "Brownout" in linea:
                t = time.time() - t0
                print(f"  {t:5.1f} s  [{etapa}]  {linea}", flush=True)
                if "Motivo del reinicio" in linea:
                    reinicios.append((vez, round(t, 1), etapa, linea.split(":", 1)[1].strip()))
            elif linea.startswith(">> DIAGNOSTICO"):
                print(f"  {time.time() - t0:5.1f} s  {linea}", flush=True)
        if "terminado" in buf or any(r[0] == vez for r in reinicios):
            pass
    print(f"  latidos recibidos: {latidos}", flush=True)
s.write(b"p\n"); time.sleep(0.3)
s.close()

print("\n=== RESUMEN ===")
if not reinicios:
    print("Ningún reinicio.")
for vez, t, etapa, motivo in reinicios:
    print(f"vuelta {vez}: a los {t} s, etapa '{etapa}': {motivo}")
