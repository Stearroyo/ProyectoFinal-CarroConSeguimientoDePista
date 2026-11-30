"""Herramienta de PC: entrenar, evaluar y ver el carrito en el simulador.

Ejemplos:
    py entrenar.py radio                       # radio de giro con las medidas de config_carro.py
    py entrenar.py comparar --pista foto       # 'solo adelante' vs 'regla de 3 tiempos'
    py entrenar.py entrenar --episodios 8000   # entrena y guarda q_tabla.npy
    py entrenar.py entrenar --aleatorio --episodios 8000   # versión robusta para el carro real
    py entrenar.py evaluar                     # evalúa q_tabla.npy contra la regla en todas las pistas
    py entrenar.py ver --conductor tabla --pista foto      # dibuja un recorrido (necesita matplotlib)
    py entrenar.py entrenar --ver              # entrena mostrando una ventana en vivo
    py entrenar.py animar --pista foto         # animación del carro manejando (ventana)
    py entrenar.py animar --pista foto --gif carrito.gif   # ... o guardada como GIF
"""
import argparse
import json
import math
import os
import time
from datetime import datetime

import numpy as np

import config_carro as C
from comun import CONDUCTORES, VERSION_ESTADO, ConductorConBifurcacion, conductor_tabla
from simulador import Env, evaluate, radio_giro, train

PISTAS = ["curvas", "esquinas", "foto", "mixta"]
# Medidas que se guardan junto con la tabla; la Pi avisa si no coinciden.
CLAVES_MEDIDAS = ["L", "DMAX_GRADOS", "V", "V_REVERSA", "DT", "SX", "SY", "SIG", "ANCHO_LINEA",
                  "T_DIRECCION_TOPE", "T_DIRECCION_CENTRO"]
PASOS_BIF = int(C.BIF_SEG / C.DT)


def medidas_actuales():
    return {k: getattr(C, k) for k in CLAVES_MEDIDAS}


def imprimir(nombre, res):
    pasos = res['pasos'] if res['pasos'] is not None else '-'
    rama = f"   rama pedida {res['rama']:.0%}" if res.get('rama') is not None else ""
    print(f"  {nombre:<10} completadas {res['completadas']:>6.1%}   avance {res['avance']:>6.1%}   "
          f"reversa {res['reversa']:>5.1%}   pasos al completar {pasos}{rama}", flush=True)


def cargar_tabla(ruta):
    """Devuelve (Q, versión del estado). Las tablas sin versión guardada son de la versión 1."""
    Q = np.load(ruta)
    meta_ruta = os.path.splitext(ruta)[0] + ".json"
    version = 1
    if os.path.exists(meta_ruta):
        with open(meta_ruta, encoding="utf-8") as f:
            meta = json.load(f)
        version = meta.get("version_estado", 1)
        distintas = {k: (v, getattr(C, k)) for k, v in meta.get("medidas", {}).items()
                     if k in CLAVES_MEDIDAS and abs(v - getattr(C, k)) > 1e-9}
        if distintas:
            print("  AVISO: la tabla se entrenó con otras medidas:")
            for k, (antes, ahora) in distintas.items():
                print(f"    {k}: tabla {antes}  config {ahora}")
    return Q, version


def base_por_nombre(nombre):
    """Conductor sin envoltorio: 'adelante', 'regla' o 'predictivo'."""
    if nombre == "predictivo":
        from conductor_predictivo import crear
        return crear("predictivo")
    return CONDUCTORES[nombre]


def conductores(Q=None):
    """(nombre, conductor). Regla, predictivo y tabla eligen rama en las bifurcaciones."""
    lista = [("adelante", CONDUCTORES["adelante"]),
             ("regla", ConductorConBifurcacion(CONDUCTORES["regla"], PASOS_BIF)),
             ("predictivo", ConductorConBifurcacion(base_por_nombre("predictivo"), PASOS_BIF))]
    if Q is not None:
        lista.append(("tabla Q", ConductorConBifurcacion(conductor_tabla(Q), PASOS_BIF)))
    return lista


def evaluar_todo(Q, version, n, aleatorio, pistas=PISTAS):
    res = {}
    for pista in pistas:
        print(f" Pistas '{pista}':")
        for nombre, pol in conductores(Q):
            res[f"{pista} {nombre}"] = r = evaluate(pol, n=n, aleatorio=aleatorio, pista=pista,
                                                    version_estado=version)
            imprimir(nombre, r)
    return res


# ----------------------------------------------------------------------
def cmd_radio(a):
    r = radio_giro()
    print(f"Distancia entre ejes L = {C.L * 100:.1f} cm, ángulo máximo = {C.DMAX_GRADOS}°")
    print(f"Radio mínimo de giro (eje trasero): {r * 100:.1f} cm   -> diámetro {2 * r * 100:.1f} cm")
    print(f"Radio que recorren los sensores:    {math.hypot(r, C.SX) * 100:.1f} cm")
    print("Compáralo con el carro real: ruedas al tope, una vuelta completa, mide el círculo.")
    print(f"Curvas del simulador: radio {C.RADIO_MIN * 100:.0f} a {C.RADIO_MAX * 100:.0f} cm.")


def cmd_comparar(a):
    print(f"Evaluando en {a.pistas} pistas '{a.pista}' nuevas{' (medidas aleatorias)' if a.aleatorio else ''}...")
    for nombre, pol in conductores():
        imprimir(nombre, evaluate(pol, n=a.pistas, aleatorio=a.aleatorio, pista=a.pista))


def cmd_entrenar(a):
    Q0 = None
    if a.desde:
        Q0, a.estado = cargar_tabla(a.desde)
    print(f"Entrenando {a.episodios} pistas '{a.pista}' (aleatorio={a.aleatorio}, "
          f"costo por paso={a.costo_paso}, estado versión {a.estado})...", flush=True)
    try:
        from visual import MonitorEntrenamiento
        monitor = MonitorEntrenamiento(a.episodios, vivo=a.ver, cada=a.ver_cada)
    except ImportError:
        monitor = None
        print("(sin matplotlib: no se guarda la curva de aprendizaje)")
    t = time.time()
    Q = train(a.episodios, seed=a.semilla, aleatorio=a.aleatorio, costo_paso=a.costo_paso, Q=Q0,
              pista=a.pista, version_estado=a.estado, al_episodio=monitor)
    dur = time.time() - t
    print(f"Listo en {dur:.0f} s.")

    np.save(a.salida, Q)
    meta = dict(fecha=datetime.now().isoformat(timespec="seconds"), episodios=a.episodios,
                aleatorio=a.aleatorio, costo_paso=a.costo_paso, pista=a.pista, semilla=a.semilla,
                version_estado=a.estado, segundos=round(dur), medidas=medidas_actuales())
    meta_ruta = os.path.splitext(a.salida)[0] + ".json"
    if monitor is not None:
        meta["curva"] = [[int(e), round(p, 1), round(r, 1)] for e, p, r, _ in monitor.curva]
        curva_ruta = os.path.splitext(a.salida)[0] + "_curva.png"
        monitor.guardar(curva_ruta)
        print(f"Curva de aprendizaje guardada en {curva_ruta}")

    def guardar_meta():
        with open(meta_ruta, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

    guardar_meta()                     # se guarda ya, por si la evaluación se interrumpe
    print(f"\nEvaluando en {a.pistas} pistas nuevas de cada tipo "
          f"(medidas {'aleatorias' if a.aleatorio else 'nominales'})...")
    meta["resultados"] = evaluar_todo(Q, a.estado, a.pistas, a.aleatorio)
    guardar_meta()
    print(f"\nTabla guardada en {a.salida} (y datos del entrenamiento en {meta_ruta}).")
    print("Cópiala a la Raspberry Pi junto con config_carro.py.")


def cmd_evaluar(a):
    Q, version = cargar_tabla(a.tabla)
    print(f"Evaluando en {a.pistas} pistas nuevas{' (medidas aleatorias)' if a.aleatorio else ''}...")
    evaluar_todo(Q, version, a.pistas, a.aleatorio, PISTAS if a.pista == "todas" else [a.pista])


def cmd_ver(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    version = VERSION_ESTADO
    if a.conductor == "tabla":
        Q, version = cargar_tabla(a.tabla); base = conductor_tabla(Q)
    else:
        base = base_por_nombre(a.conductor)
    pol = ConductorConBifurcacion(base, PASOS_BIF)
    env = Env(a.semilla, a.aleatorio, pista=a.pista, version_estado=version); env.reset()
    done = False; ok = False; avisos = []
    while not done:
        _, _, done, ok = env.step(pol(env.perc))
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif); avisos.append((env.camino[-1], env.aviso_bif))
    cam = np.array(env.camino)
    fig, ax = plt.subplots(figsize=(8, 8))
    ax.plot(env.tr.pts[:, 0], env.tr.pts[:, 1], color="0.2", lw=4, alpha=0.3, label="cinta")
    if env.tr.bifs:
        for i0, _, i1 in env.tr.bifs:
            ax.plot(env.tr.alt[i0:i1 + 1, 0], env.tr.alt[i0:i1 + 1, 1], color="0.2", lw=4, alpha=0.3)
    for d, color, etiqueta in ((1, "tab:blue", "adelante"), (-1, "tab:red", "reversa")):
        m = cam[:, 2] == d
        ax.scatter(cam[m, 0], cam[m, 1], s=3, color=color, label=etiqueta)
    for (x, y, _), lado in avisos:
        ax.annotate(f"aviso: rama {'izq' if lado > 0 else 'der'}", (x, y), fontsize=8, color="tab:green")
    ax.set_aspect("equal"); ax.legend(loc="best")
    estado = "COMPLETÓ" if ok else "NO completó"
    ramas = ""
    if env.tr.bifs:
        bien = sum(l == t for l, t in zip(env.bif_lado, env.bif_tomada))
        ramas = f", rama pedida {bien}/{len(env.tr.bifs)}"
    ax.set_title(f"'{a.conductor}', pista '{a.pista}' {a.semilla}: {estado} en {env.t} pasos "
                 f"({env.t * C.DT:.1f} s){ramas}")
    salida = a.salida or f"recorrido_{a.pista}_{a.conductor}_{a.semilla}.png"
    fig.savefig(salida, dpi=110, bbox_inches="tight")
    print(f"{estado} en {env.t} pasos{ramas}. Dibujo guardado en {salida}")


def cmd_animar(a):
    from visual import animar
    version = VERSION_ESTADO
    if a.conductor == "tabla":
        Q, version = cargar_tabla(a.tabla); base = conductor_tabla(Q)
    else:
        base = base_por_nombre(a.conductor)
    pol = ConductorConBifurcacion(base, PASOS_BIF)
    env = Env(a.semilla, a.aleatorio, pista=a.pista, version_estado=version); env.reset()
    ok, pasos = animar(env, pol, titulo=f"'{a.conductor}', pista '{a.pista}' {a.semilla}",
                       gif=a.gif, cada=a.cada, fps=a.fps, zoom=a.zoom)
    print(f"{'COMPLETÓ' if ok else 'NO completó'} en {pasos} pasos."
          + (f" Animación guardada en {a.gif}" if a.gif else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("radio", help="radio de giro con las medidas actuales").set_defaults(f=cmd_radio)

    s = sub.add_parser("comparar", help="evaluar 'adelante' y 'regla'")
    s.add_argument("--pistas", type=int, default=200)
    s.add_argument("--aleatorio", action="store_true")
    s.add_argument("--pista", choices=PISTAS, default=C.TIPO_PISTA)
    s.set_defaults(f=cmd_comparar)

    s = sub.add_parser("entrenar", help="entrenar la tabla Q y guardarla")
    s.add_argument("--episodios", type=int, default=8000)
    s.add_argument("--aleatorio", action="store_true", help="variar medidas, ruido y retraso en cada pista")
    s.add_argument("--costo-paso", type=float, default=0.0, help="castigo por paso (premia terminar rápido)")
    s.add_argument("--semilla", type=int, default=0)
    s.add_argument("--pistas", type=int, default=150, help="pistas para evaluar al final")
    s.add_argument("--desde", help="seguir entrenando desde una tabla existente")
    s.add_argument("--pista", choices=PISTAS, default=C.TIPO_PISTA, help="tipo de pista para entrenar")
    s.add_argument("--estado", type=int, choices=[1, 2], default=VERSION_ESTADO,
                   help="versión del estado (2 = con memoria de cuánto lleva perdida la línea)")
    s.add_argument("--salida", default=C.ARCHIVO_TABLA)
    s.add_argument("--ver", action="store_true", help="ventana en vivo con el último recorrido y la curva")
    s.add_argument("--ver-cada", type=int, default=25, help="cada cuántas pistas se actualiza la ventana")
    s.set_defaults(f=cmd_entrenar)

    s = sub.add_parser("evaluar", help="evaluar una tabla guardada")
    s.add_argument("--tabla", default=C.ARCHIVO_TABLA)
    s.add_argument("--pistas", type=int, default=150)
    s.add_argument("--aleatorio", action="store_true")
    s.add_argument("--pista", choices=PISTAS + ["todas"], default="todas")
    s.set_defaults(f=cmd_evaluar)

    s = sub.add_parser("ver", help="dibujar un recorrido en un PNG")
    s.add_argument("--conductor", choices=["adelante", "regla", "predictivo", "tabla"], default="predictivo")
    s.add_argument("--tabla", default=C.ARCHIVO_TABLA)
    s.add_argument("--semilla", type=int, default=1, help="cuál pista")
    s.add_argument("--aleatorio", action="store_true")
    s.add_argument("--pista", choices=PISTAS, default=C.TIPO_PISTA)
    s.add_argument("--salida")
    s.set_defaults(f=cmd_ver)

    s = sub.add_parser("animar", help="animación del carro manejando una pista")
    s.add_argument("--conductor", choices=["adelante", "regla", "predictivo", "tabla"], default="predictivo")
    s.add_argument("--tabla", default=C.ARCHIVO_TABLA)
    s.add_argument("--semilla", type=int, default=1, help="cuál pista")
    s.add_argument("--aleatorio", action="store_true")
    s.add_argument("--pista", choices=PISTAS, default=C.TIPO_PISTA)
    s.add_argument("--gif", help="guardar en este archivo .gif en vez de mostrar la ventana")
    s.add_argument("--cada", type=int, default=1, help="dibujar 1 de cada N pasos (más rápido)")
    s.add_argument("--fps", type=int, default=20, help="cuadros por segundo (20 = tiempo real)")
    s.add_argument("--zoom", action="store_true", help="la cámara sigue al carro de cerca")
    s.set_defaults(f=cmd_animar)

    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
