"""Fases 1, 4 y 5: probar cada acción sola y medir el carro.

    python3 pi_probar_acciones.py

Órdenes (escribir y Enter):
    0..5 [seg]   ejecutar esa acción (por defecto 0,5 s). Ej: "2 1.5"
    t            probar las 6 acciones seguidas, 0,5 s cada una
    v [seg]      vuelta con ruedas al tope a la izquierda (para medir el radio de giro, Fase 5)
    m [seg]      medir velocidad: adelante recto por N segundos (mide cuánto avanzó)
    q            salir

¡Con el carro en el piso y espacio libre, o con las ruedas en el aire!
"""
import math
import time

import config_carro as C
from comun import ACTIONS, NOMBRES
from pi_hardware import abrir_esp, crear_actuador


def ejecutar(act, esp, direccion, giro, segundos):
    fin = time.time() + segundos
    while time.time() < fin:                 # repetir la orden: el ESP para si deja de llegar
        act.mover(direccion, giro)
        time.sleep(C.DT)
    act.parar()


def main():
    esp = abrir_esp()
    act = crear_actuador(esp)
    print(__doc__)
    for i, n in enumerate(NOMBRES):
        print(f"   {i} = {n}")
    try:
        while True:
            partes = input("\n> ").strip().lower().split()
            if not partes:
                continue
            cmd, seg = partes[0], (float(partes[1]) if len(partes) > 1 else None)
            if cmd == "q":
                break
            elif cmd.isdigit() and int(cmd) < len(ACTIONS):
                print(f"   {NOMBRES[int(cmd)]}")
                ejecutar(act, esp, *ACTIONS[int(cmd)], seg or 0.5)
            elif cmd == "t":
                for i, (d, s) in enumerate(ACTIONS):
                    print(f"   {i} {NOMBRES[i]}"); ejecutar(act, esp, d, s, 0.5); time.sleep(0.5)
            elif cmd == "v":
                seg = seg or 10.0
                print(f"   adelante con ruedas a la izquierda por {seg} s. Marca el círculo y mide su diámetro.")
                ejecutar(act, esp, 1, 1, seg)
                diam = 2 * C.L / math.tan(math.radians(C.DMAX_GRADOS)) * 100
                print(f"   El simulador espera un diámetro de {diam:.0f} cm "
                      "(eje trasero). Si no coincide, ajusta L o DMAX_GRADOS.")
            elif cmd == "m":
                seg = seg or 3.0
                print(f"   adelante recto por {seg} s. Mide la distancia recorrida.")
                ejecutar(act, esp, 1, 0, seg)
                d = input("   ¿Cuántos centímetros avanzó? ").strip()
                if d:
                    print(f"   V = {float(d) / 100 / seg:.3f} m/s  (config_carro.py tiene V = {C.V})")
                    print("   Repite con reversa usando la acción 4 para V_REVERSA.")
            else:
                print("   orden no válida")
    except KeyboardInterrupt:
        pass
    finally:
        act.cerrar()
        esp.cerrar()


if __name__ == "__main__":
    main()
