"""Calibrar el sensor de color (TCS3200) del ESP32 desde la Raspberry Pi.

    python3 pi_calibrar_color.py            # calibra los 6 colores, uno por uno (también desde la interfaz)
    python3 pi_calibrar_color.py probar     # solo muestra qué color ve (10 s)
    python3 pi_calibrar_color.py lista      # muestra la tabla guardada en el ESP32
    python3 pi_calibrar_color.py borrar     # vuelve a la tabla de fábrica

Necesita carrito_esp32.ino cargado en el ESP32. El carro se queda quieto todo el tiempo.
Se mueve a mano: poner el sensor de color sobre cada cosa (la cinta negra, el piso blanco y
las marcas de color de la pista) cuando lo pida. La calibración queda guardada en el ESP32.
En la PC (para probar):  CARRITO_PUERTO=COM3 py pi_calibrar_color.py
"""
import sys
import time

import serial

import config_carro as C
from pi_hardware import COLORES, buscar_puerto

QUE_ES = {
    "NEGRO": "la CINTA NEGRA de la pista",
    "BLANCO": "el PISO BLANCO (fuera de la cinta)",
    "ROJO": "una marca ROJA",
    "VERDE": "una marca VERDE",
    "AZUL": "una marca AZUL",
    "AMARILLO": "una marca AMARILLA (la de las bifurcaciones)",
}
N = len(COLORES)


def abrir():
    s = serial.Serial(buscar_puerto(), C.BAUDIOS, timeout=0.5)
    time.sleep(2.5)                 # el ESP32 se reinicia al abrir el puerto
    s.reset_input_buffer()
    return s


def pedir(s, orden, prefijo, n=1, espera=5.0):
    """Manda una orden y devuelve las primeras n líneas que empiecen con `prefijo`."""
    s.reset_input_buffer()
    s.write((orden + "\n").encode())
    resp, fin = [], time.time() + espera
    while len(resp) < n and time.time() < fin:
        linea = s.readline().decode("ascii", "ignore").strip()
        if linea.startswith(prefijo):
            resp.append(linea)
    if len(resp) < n:
        raise RuntimeError(f"El ESP32 no respondió a {orden!r}. ¿Tiene cargado carrito_esp32.ino (versión con K)?")
    return resp


def tabla(s):
    filas = {}
    for linea in pedir(s, "K,L", "K,", n=N):
        p = linea.split(",")
        filas[int(p[1])] = (float(p[2]), float(p[3]), float(p[4]))
    return filas


def caracteristicas(rgb, blanco):
    rn, gn, bn = (v / w for v, w in zip(rgb, blanco))
    suma = rn + gn + bn
    return (rn / suma, gn / suma, bn / suma, suma / 3)


def distancia(a, b, blanco):
    """La misma que usa el ESP32 para decidir el color (PESO_BRILLO = 0.25)."""
    x, y = caracteristicas(a, blanco), caracteristicas(b, blanco)
    return sum((x[i] - y[i]) ** 2 for i in range(3)) + 0.25 ** 2 * (x[3] - y[3]) ** 2


def distancia_tono(a, b, blanco):
    """La que usa el ESP32 para clasificar: solo el tono (proporción de R, G, B), sin el brillo."""
    x, y = caracteristicas(a, blanco), caracteristicas(b, blanco)
    return sum((x[i] - y[i]) ** 2 for i in range(3))


def revisar(filas):
    """Avisa si dos colores quedaron muy parecidos (el ESP32 los confundiría)."""
    blanco = filas[1]
    usados = [1, 2, 3, 4, 5]                    # fondo, rojo, verde, azul, amarillo (el negro no se usa)
    d, i, j = min((distancia_tono(filas[i], filas[j], blanco), i, j) for i in usados for j in usados if i < j)
    print(f"\nLos dos colores más parecidos: {COLORES[i]} y {COLORES[j]} (separación {d:.4f}).")
    if d < 0.004:
        print("  OJO: están demasiado cerca, los va a confundir. Repite esos dos con el sensor bien centrado\n"
              "  sobre la marca y a la misma altura que cuando anda el carro.")
    else:
        print("  Bien: se distinguen.")


def calibrar(s):
    print("CALIBRAR EL SENSOR DE COLOR\n"
          "Para cada color, pon el carro de modo que el sensor de color quede ENCIMA (centrado, a la\n"
          "altura normal, con las ruedas en el piso) y presiona Enter. Mide en ~1 s.\n"
          "Si la pista no tiene alguno de los colores, escribe 's' + Enter para saltarlo.\n")
    for i, nombre in enumerate(COLORES):
        if nombre == "NEGRO":
            continue                            # el negro ya no se usa: el sensor solo busca colores
        r = input(f"{i + 1}/{N}  Sensor sobre {QUE_ES[nombre]} y Enter (s = saltar): ").strip().lower()
        if r == "s":
            print("   saltado (se queda el valor anterior)")
            continue
        linea = pedir(s, f"K,{i}", "K,", espera=6.0)[0]
        if "ERROR" in linea:
            print("   ERROR: el sensor de color no responde. Revisa los cables (S0 25, S1 26, S2 27, S3 33, OUT 34).")
            return
        p = linea.split(",")
        print(f"   {nombre}: R {p[2]}  G {p[3]}  B {p[4]}  (guardado)")
    revisar(tabla(s))
    print("\nAhora prueba que los reconoce:")
    probar(s)


def probar(s, segundos=10):
    print(f"Mueve el sensor sobre los colores. Durante {segundos} s muestro el color CONFIRMADO\n"
          "(el que usa el carro para las acciones) y cuántos segmentos lleva de cada uno:")
    s.reset_input_buffer()
    fin, ultimo = time.time() + segundos, None
    while time.time() < fin:
        linea = s.readline().decode("ascii", "ignore").strip()
        if not linea.startswith("S,"):
            continue
        p = linea.split(",")
        if len(p) < 7:
            print("   El ESP32 no manda el color (¿firmware viejo?)."); return
        c = int(p[3])
        texto = (f"   ve: {COLORES[c] if 0 <= c < N else '(todavía nada)':8s}   "
                 f"segmentos rojo {p[4]}  verde {p[5]}  azul {p[6]}"
                 + (f"  amarillo {p[7]}" if len(p) > 7 else ""))
        if texto != ultimo:
            print(texto, flush=True); ultimo = texto


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "calibrar"
    s = abrir()
    try:
        if modo == "probar":
            probar(s)
        elif modo == "lista":
            for i, (r, g, b) in sorted(tabla(s).items()):
                print(f"{COLORES[i]:7s} R {r:6.0f}  G {g:6.0f}  B {b:6.0f}")
            revisar(tabla(s))
        elif modo == "borrar":
            print(pedir(s, "K,B", "K,")[0])
            print("Listo: al reiniciar el ESP32 usa la tabla de fábrica.")
        else:
            calibrar(s)
    finally:
        s.close()


if __name__ == "__main__":
    main()
