"""Pasa los parámetros del mejor conductor (pruebas_optimizacion/resultados.json) al ESP32 y a Python.

    py aplicar_optimizacion.py            # usa el mejor de la validación
    py aplicar_optimizacion.py --puesto 2 # usa el segundo, etc.
    py aplicar_optimizacion.py --carpeta pruebas_optimizacion_potente

Cambia las constantes de esp32/carrito_solo/conductor.h y la variante "predictivo" de
conductor_predictivo.py, para que el carro y el simulador sigan decidiendo exactamente igual.
"""
import argparse
import json
import os
import re

AQUI = os.path.dirname(os.path.abspath(__file__))
H = os.path.join(AQUI, "esp32", "carrito_solo", "conductor.h")
PY = os.path.join(AQUI, "conductor_predictivo.py")

# nombre en Python -> nombre en conductor.h
NOMBRES_C = dict(u_e="U_E", kd="KD", umbral="UMBRAL", pasos_agudo="PASOS_AGUDO", pasos_tope="PASOS_TOPE",
                 busqueda="BUSQUEDA", hueco="HUECO_P", extra_reversa="EXTRA_REVERSA", max_reversa="MAX_REVERSA",
                 salir_otro="SALIR_OTRO", max_girar="MAX_GIRAR", voltear="VOLTEAR", min_reversa="MIN_REVERSA",
                 min_girar="MIN_GIRAR", salir_girar="SALIR_GIRAR", prep="PREP", prep_max="PREP_MAX",
                 escalar="ESCALAR", rev_fuerte="REV_FUERTE", girar_fuerte="GIRAR_FUERTE",
                 lado_visto="LADO_VISTO")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puesto", type=int, default=1)
    ap.add_argument("--carpeta", default="pruebas_optimizacion")
    a = ap.parse_args()
    res = json.load(open(os.path.join(AQUI, a.carpeta, "resultados.json"), encoding="utf-8"))
    elegido = res["fase3"][a.puesto - 1]
    p = elegido["params"]
    print(f"Puesto {a.puesto}: puntaje {elegido['puntaje']}, completadas {elegido['completadas']:.0%}")

    h = open(H, encoding="utf-8").read()
    for k, nombre in NOMBRES_C.items():
        if k not in p:
            continue                      # resultados viejos sin este parámetro
        v = p[k]
        texto = f"{v:.3f}" if isinstance(v, float) else str(int(v))
        # NOMBRE = número   (sirve para "const int A = 1;", "int A = 1, B = 2;" y "const float A = 0.1, ...")
        # solo en líneas de declaración (que empiezan con int/const/float), nunca en comentarios
        nuevo, n = re.subn(rf"^((?:const\s+)?(?:int|float)\b[^;\n/]*?\b{nombre}\s*=\s*)[-0-9.]+",
                           rf"\g<1>{texto}", h, count=1, flags=re.M)
        if n != 1:
            raise SystemExit(f"No encontré {nombre} en conductor.h")
        h = nuevo
    open(H, "w", encoding="utf-8").write(h)

    py = open(PY, encoding="utf-8").read()
    ini = py.index('    "predictivo": dict(')
    fin = py.index("\n", py.index(")", ini))          # termina en el paréntesis que cierra el dict
    # el dict puede ocupar varias líneas: buscar el cierre real contando paréntesis
    nivel, i = 0, py.index("dict(", ini) + 4
    while True:
        if py[i] == "(":
            nivel += 1
        elif py[i] == ")":
            nivel -= 1
            if nivel == 0:
                break
        i += 1
    fin = py.index("\n", i)
    campos = ", ".join(f"{k}={v!r}" for k, v in p.items())
    nueva = (f'    "predictivo": dict({campos}),   # optimizado con optimizar_conductor.py (en pasos)')
    py = py[:ini] + nueva + py[fin:]
    open(PY, "w", encoding="utf-8").write(py)
    print("Listo: conductor.h y conductor_predictivo.py actualizados.")


if __name__ == "__main__":
    main()
