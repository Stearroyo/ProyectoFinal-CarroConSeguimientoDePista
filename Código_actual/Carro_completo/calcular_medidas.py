"""Convierte las mediciones del carro en los valores de config_carro.py y los guarda.

    py calcular_medidas.py

Pregunta los centímetros de las pruebas a/A/r/R y los cuadros del video de la dirección
(ver MEDICIONES.md). Si dejas algo en blanco, ese valor no se cambia.
Al final muestra los resultados y, si confirmas, los escribe en config_carro.py.
"""
import os
import re
import statistics

RUTA_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config_carro.py")


def pedir_lista(texto):
    """Lee uno o varios números separados por espacios (las repeticiones) y devuelve el promedio."""
    while True:
        r = input(texto).strip().replace(",", ".")
        if not r:
            return None
        try:
            valores = [float(x) for x in r.split()]
            return statistics.mean(valores)
        except ValueError:
            print("   Escribe solo números separados por espacios, por ejemplo: 52 50 53")


def velocidad(nombre, letra_corta, letra_larga):
    print(f"\n--- {nombre} ---")
    corta = pedir_lista(f"  cm que avanzó con '{letra_corta}' (2 s), una o varias veces: ")
    larga = pedir_lista(f"  cm que avanzó con '{letra_larga}' (4 s), una o varias veces: ")
    if corta is None or larga is None:
        print("  (sin datos, no se cambia)")
        return None
    v = (larga - corta) / 2 / 100
    if v <= 0:
        print("  OJO: con 4 s avanzó menos que con 2 s. Revisa las medidas; no se cambia.")
        return None
    print(f"  -> {v:.3f} m/s  ({v * 100:.1f} cm/s)"
          f"   [arranque y frenado suman unos {max(0.0, corta - v * 200):.1f} cm]")
    return round(v, 3)


def tiempo(nombre, texto_cuadros):
    print(f"\n--- {nombre} ---")
    cuadros = pedir_lista(f"  {texto_cuadros}, una o varias veces: ")
    if cuadros is None:
        print("  (sin datos, no se cambia)")
        return None
    fps = pedir_lista("  cuadros por segundo del video (por ejemplo 240, 120 o 60): ")
    if not fps:
        print("  (sin fps, no se cambia)")
        return None
    t = cuadros / fps
    print(f"  -> {t:.3f} s")
    return round(t, 3)


def escribir(cambios):
    with open(RUTA_CONFIG, encoding="utf-8") as f:
        texto = f.read()
    for nombre, valor in cambios.items():
        patron = re.compile(rf"^({nombre}\s*=\s*)[-0-9.]+(.*)$", re.M)
        if not patron.search(texto):
            print(f"  No encontré {nombre} en config_carro.py; ponlo a mano: {nombre} = {valor}")
            continue
        texto = patron.sub(lambda m: m.group(1) + str(valor) + m.group(2).replace("(SUPUESTA)", "(MEDIDA)"),
                           texto, count=1)
    with open(RUTA_CONFIG, "w", encoding="utf-8") as f:
        f.write(texto)


def main():
    print(__doc__)
    cambios = {}
    v = velocidad("Velocidad hacia ADELANTE", "a", "A")
    if v: cambios["V"] = v
    v = velocidad("Velocidad en REVERSA", "r", "R")
    if v: cambios["V_REVERSA"] = v
    t = tiempo("Dirección: del centro al TOPE",
               "cuadros desde que se ENCIENDE el LED hasta que la rueda deja de moverse")
    if t: cambios["T_DIRECCION_TOPE"] = t
    t = tiempo("Dirección: del tope al CENTRO (resorte)",
               "cuadros desde que se APAGA el LED hasta que la rueda queda recta")
    if t: cambios["T_DIRECCION_CENTRO"] = t

    print("\n--- Comprobación del radio de giro (opcional) ---")
    diam = pedir_lista("  diámetro del círculo de la prueba 'v', en cm: ")
    if diam:
        import math
        import config_carro as C
        esperado = 2 * C.L / math.tan(math.radians(C.DMAX_GRADOS)) * 100
        print(f"  medido {diam:.0f} cm, el simulador espera {esperado:.0f} cm "
              f"(con L = {C.L * 100:.0f} cm y {C.DMAX_GRADOS}°).")
        if abs(diam - esperado) > 0.15 * esperado:
            dmax = math.degrees(math.atan(2 * C.L / (diam / 100)))
            print(f"  Hay más de 15 % de diferencia. Con ese círculo, el ángulo real sería {dmax:.1f}°.")
            if input("  ¿Usar ese ángulo en config_carro.py? (s/n): ").strip().lower() == "s":
                cambios["DMAX_GRADOS"] = round(dmax, 1)

    if not cambios:
        print("\nNo hay cambios.")
        return
    print("\nValores nuevos:")
    for k, v in cambios.items():
        print(f"  {k} = {v}")
    if input("\n¿Guardarlos en config_carro.py? (s/n): ").strip().lower() == "s":
        escribir(cambios)
        print("Guardado. Ahora vuelve a entrenar:  py entrenar.py entrenar --pista mixta --aleatorio")
    else:
        print("No se guardó nada.")


if __name__ == "__main__":
    main()
