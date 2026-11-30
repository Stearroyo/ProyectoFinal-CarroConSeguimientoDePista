"""Fase 3: calibrar los sensores.

    python3 pi_calibrar.py            # paso 1: blanco y negro -> guarda calibracion.json
    python3 pi_calibrar.py barrido    # paso 2: mide la caída de la lectura -> sugiere SIG

Con el motor apagado (o las ruedas en el aire). Se mueve el carro a mano.
"""
import argparse
import csv
import math
import time

import config_carro as C
from pi_hardware import Calibracion, abrir_esp


def juntar(esp, segundos):
    datos = []; fin = time.time() + segundos
    while time.time() < fin:
        c = esp.esperar_lectura(timeout=1.0)
        if c is None:
            raise RuntimeError("No llegan lecturas del ESP.")
        datos.append(c)
    return datos


def promedio(datos, i):
    return sum(d[i] for d in datos) / len(datos)


def calcular(blanco, barr):
    """blanco: lecturas crudas (izq, der) sobre blanco; barr: lecturas cruzando la línea varias veces.
    Devuelve (Calibracion, avisos). También lo usa el botón de la interfaz."""
    b = [promedio(blanco, 0), promedio(blanco, 1)]
    n = []
    for i in (0, 1):
        # el valor más alejado del blanco es la línea; uso el percentil 98 para ignorar picos
        dist = sorted(barr, key=lambda d: abs(d[i] - b[i]))
        n.append(dist[int(0.98 * (len(dist) - 1))][i])
    avisos = []
    for nombre, bi, ni in (("izquierdo", b[0], n[0]), ("derecho", b[1], n[1])):
        if abs(ni - bi) < 300:
            avisos.append(f"AVISO: el sensor {nombre} casi no cambia ({bi:.0f} -> {ni:.0f}). "
                          "Revisa la altura del sensor, la conexión o el potenciómetro del módulo.")
        if ni < bi:
            avisos.append(f"(el sensor {nombre} da valores más bajos sobre la línea: se corrige solo)")
    cal = Calibracion({"izq": {"blanco": b[0], "negro": n[0]},
                       "der": {"blanco": b[1], "negro": n[1]},
                       "fecha": time.strftime("%Y-%m-%d %H:%M")})
    return cal, avisos


def blanco_negro(esp):
    input("1) Pon el carro con los DOS sensores sobre fondo BLANCO (lejos de la línea) y presiona Enter...")
    blanco = juntar(esp, 2.0)
    b = [promedio(blanco, 0), promedio(blanco, 1)]
    print(f"   blanco: izq {b[0]:.0f}  der {b[1]:.0f}")

    input("2) Al presionar Enter, durante 8 s mueve el carro DESPACIO de lado a lado,\n"
          "   cruzando la línea varias veces para que cada sensor pase por encima... ")
    print("   moviendo...", flush=True)
    barr = juntar(esp, 8.0)
    cal, avisos = calcular(blanco, barr)
    n = (cal.datos["izq"]["negro"], cal.datos["der"]["negro"])
    print(f"   línea:  izq {n[0]:.0f}  der {n[1]:.0f}")
    for aviso in avisos:
        print(f"   {aviso}")
    cal.guardar()
    print(f"\nGuardado en {C.ARCHIVO_CALIBRACION}.")
    print("Comprueba con: python3 pi_leer_sensores.py  (centrado -> error cerca de 0;\n"
          "línea a la izquierda -> error positivo; a la derecha -> negativo)")


def ajustar_sig(filas, sy=C.SY, ancho=C.ANCHO_LINEA):
    """filas: (x_m, izq, der) con x = posición de la línea respecto al centro del carro
    (positivo = línea a la izquierda). Ajusta lectura = exp(-d²/SIG²)."""
    num = den = 0.0
    for x, l, r in filas:
        for v, d in ((l, abs(x - sy)), (r, abs(x + sy))):
            d = max(0.0, d - ancho / 2)
            if 0.05 < v < 0.95 and d > 0:
                y = -math.log(v)
                num += d * d * y; den += d ** 4
    return math.sqrt(den / num) if num > 0 else None


def barrido(esp):
    cal = Calibracion.cargar()
    pasos = [round(-4 + 0.5 * i, 1) for i in range(17)]        # -4 a 4 cm cada 0,5 cm
    print("Pon el carro recto sobre la línea. Vas a correrlo de lado en pasos de medio centímetro.")
    print("Posición = dónde está la línea respecto al CENTRO entre los dos sensores:")
    print("  positivo = la línea queda a la IZQUIERDA del centro, negativo = a la DERECHA.\n")
    filas = []
    for x in pasos:
        r = input(f"  Línea a {x:+.1f} cm. Coloca el carro y presiona Enter (o escribe 'fin'): ")
        if r.strip().lower() == "fin":
            break
        datos = [cal.normalizar(c) for c in juntar(esp, 1.0)]
        l, rr = promedio(datos, 0), promedio(datos, 1)
        filas.append((x / 100, l, rr))
        print(f"      izq {l:.2f}  der {rr:.2f}  error {l - rr:+.2f}")

    with open("barrido_sensores.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["linea_cm", "izq", "der"])
        for x, l, r in filas:
            w.writerow([round(x * 100, 1), round(l, 3), round(r, 3)])
    print("\nLecturas guardadas en barrido_sensores.csv")

    pos = [l - r for x, l, r in filas if x > 0.005]
    neg = [l - r for x, l, r in filas if x < -0.005]
    if pos and neg and not (sum(pos) > 0 > sum(neg)):
        print("AVISO: el signo del error está al revés. Revisa si los cables izquierdo y derecho están cruzados.")
    sig = ajustar_sig(filas)
    if sig:
        print(f"SIG sugerido: {sig:.4f} m  (ahora config_carro.py tiene SIG = {C.SIG})")
        print("Cámbialo en config_carro.py y vuelve a entrenar en la PC.")
    else:
        print("No pude ajustar SIG: hacen falta lecturas intermedias (entre 0,05 y 0,95).")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("modo", nargs="?", default="blanco-negro", choices=["blanco-negro", "barrido"])
    a = p.parse_args()
    esp = abrir_esp()
    try:
        blanco_negro(esp) if a.modo == "blanco-negro" else barrido(esp)
    finally:
        esp.cerrar()


if __name__ == "__main__":
    main()
