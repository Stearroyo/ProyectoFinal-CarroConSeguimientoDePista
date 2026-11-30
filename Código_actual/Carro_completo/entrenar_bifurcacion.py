"""Entrena la maniobra de las bifurcaciones como pasa en la pista real.

    py entrenar_bifurcacion.py             # búsqueda + validación (~10 min con 8 núcleos)
    py entrenar_bifurcacion.py --rapido
    py entrenar_bifurcacion.py --ronda2     # rangos más amplios alrededor del mejor de la primera ronda
    py entrenar_bifurcacion.py --fuerte     # ~150.000 pistas (~35-40 min con 8 núcleos)

Situación real (29/11/2026): la marca AMARILLA está puesta de modo que, cuando el carro frena por ella,
los sensores de la cinta ya están casi EN la V. El carro queda DETENIDO esperando que elijan la rama y
después hace la maniobra. Aquí:
  - pistas tipo "foto" y "mixta" (con V de 45° como la real), física sorteada (perfil logs2);
  - el aviso llega cuando los sensores están entre 2 cm ANTES y 20 cm DESPUÉS del inicio de la V
    (sorteado; muchas veces en el hueco entre las ramas), con el carro detenido (velocidad 0);
  - la rama pedida se sortea.
Se comparan: la maniobra actual (seguir el borde), la versión 2 y la maniobra DECIDIDA con muchos
valores (reversa, giro en la reversa, avance al tope, ventana, búsqueda). Puntaje: % de V donde tomó la
rama pedida (y, de desempate, % de pistas completadas).
Resultados: pruebas_bifurcacion/RESUMEN.md y resultados.json.
"""
import argparse
import json
import math
import os
import random
import sys
import time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import config_carro as C  # noqa: E402
import optimizar_conductor as O  # noqa: E402

# maniobra versión 2 (ver bifurcacion_decidida.py)
ESPACIO = dict(buscar_atras=(10, 40), reversa=(0, 12), giro_reversa=(0, 1), avance_min=(0, 8), avance=(4, 20),
               cortar=(0, 1), ventana=(30, 90), busca=(0, 15), busca_atras=(0, 20), memoria=(0, 1),
               umbral=(0.35, 0.65))
# física para este entrenamiento: como logs2, pero el giro varía más y puede ser más fuerte de cualquier lado.
# En la pista real (modo Raspberry) se pasaba de la rama IZQUIERDA: allá gira más a la izquierda de lo que
# supone logs2 (derecha al 40-85 %). Aquí el tope cambia ±20 % y la derecha va del 55 % al 110 % de la izquierda.
O.PERFILES["bifurcacion"] = dict(O.PERFIL_LOGS2, dmax=(0.8, 1.2), der=(0.55, 1.10))

# dónde quedan los sensores de la cinta cuando el carro frena por el amarillo, respecto al inicio de la V.
# Prueba real del 29/11/2026: "despuesito de la V", en el hueco entre las dos ramas -> hasta 20 cm adentro
AVISO_M = (-0.02, 0.20)


def sortear(rng):
    p = {}
    for k, (a, b) in ESPACIO.items():
        p[k] = round(rng.uniform(a, b), 2) if isinstance(a, float) else rng.randint(a, b)
    return p


def pistas(semilla, n):
    rng = random.Random(semilla)
    return [(rng.choice(["foto", "foto", "foto", "mixta"]), rng.randrange(10 ** 9)) for _ in range(n)]


def correr(args):
    nombre, params, tipo, semilla = args
    import simulador
    import conductor_predictivo as CP
    from comun import ConductorConBifurcacion
    O._preparar_proceso("bifurcacion")
    rng = random.Random(semilla * 7 + 1)
    f = {k: rng.uniform(a, b) for k, (a, b) in O.RANGOS_FISICA.items()}
    env = simulador.Env(semilla, aleatorio=False, pista=tipo)
    C.TAU_MOTOR = f["tau"]
    env.reset()
    env.v_ad = C.V * f["v"]; env.v_at = C.V_REVERSA * f["v_rev"]
    env.dmax = math.radians(C.DMAX_GRADOS) * f["dmax"]; env.dmax_der = env.dmax * f["der"]
    env.sig = f["sig"]; env.ruido = f["ruido"]
    env.t_tope = C.T_DIRECCION_TOPE * f["t_dir"]; env.t_centro = C.T_DIRECCION_CENTRO * f["t_dir"]
    l, r = env._sense(); env.perc.reiniciar(l, r)
    if not env.tr.bifs:
        return nombre, 0, 0, None
    # aviso cuando los sensores están entre -4 y +10 cm del inicio de la V (como la marca amarilla real)
    rng2 = random.Random(semilla * 31 + 7)
    env.bif_aviso_idx = [i0 + int(rng2.uniform(*AVISO_M) / C.DS) for i0, _, _ in env.tr.bifs]
    base = CP.crear("predictivo")
    if nombre == "borde (actual)":
        pol = ConductorConBifurcacion(base, int(C.BIF_SEG / C.DT))
    elif nombre == "version 2":
        from bifurcacion_v2 import ConductorBifurcacionV2
        pol = ConductorBifurcacionV2(base)
    else:
        from bifurcacion_decidida import ConductorBifurcacionDecidida
        pol = ConductorBifurcacionDecidida(base, **params)
    pol.reiniciar()
    done = ok = False
    while not done:
        a = pol(env.perc)
        _, _, done, ok = env.step(a)
        if env.aviso_bif is not None:
            env.v_real = 0.0                      # el carro está DETENIDO esperando la respuesta
            pol.avisar(env.aviso_bif)
    por_lado = {1: [0, 0], -1: [0, 0]}            # lado pedido -> [bien, llegadas]
    for lado, t in zip(env.bif_lado, env.bif_tomada):
        if t != 0:
            por_lado[lado][1] += 1; por_lado[lado][0] += lado == t
    bien = por_lado[1][0] + por_lado[-1][0]; llegadas = por_lado[1][1] + por_lado[-1][1]
    return nombre, bien, llegadas, ok, por_lado


def evaluar(pool, candidatos, lista):
    tareas = [(nom, p, t, s) for nom, p in candidatos for t, s in lista]
    res = pool.map(correr, tareas, chunksize=4)
    tab = {}
    for (nom, p), i in zip(candidatos, range(len(candidatos))):
        tab[nom] = dict(params=p, bien=0, llegadas=0, ok=0, n=0, izq=[0, 0], der=[0, 0])
    for r in res:
        nom, bien, lleg, ok = r[:4]
        if ok is None:
            continue
        d = tab[nom]; d["bien"] += bien; d["llegadas"] += lleg; d["ok"] += ok; d["n"] += 1
        pl = r[4]
        d["izq"][0] += pl[1][0]; d["izq"][1] += pl[1][1]; d["der"][0] += pl[-1][0]; d["der"][1] += pl[-1][1]
    for d in tab.values():
        d["rama"] = d["bien"] / max(1, d["llegadas"])
        d["rama_izq"] = d["izq"][0] / max(1, d["izq"][1])
        d["rama_der"] = d["der"][0] / max(1, d["der"][1])
        d["completadas"] = d["ok"] / max(1, d["n"])
        d["puntaje"] = (0.6 * min(d["rama_izq"], d["rama_der"]) + 0.4 * d["rama"]
                        + 0.2 * d["completadas"])
    return tab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    ap.add_argument("--procesos", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--ronda2", action="store_true")
    ap.add_argument("--fuerte", action="store_true")
    a = ap.parse_args()
    carpeta = "pruebas_bifurcacion"
    if a.ronda2:
        carpeta = "pruebas_bifurcacion_ronda2"
    if a.fuerte:
        carpeta = "pruebas_bifurcacion_fuerte"
    carpeta += "_v2"                              # resultados de la maniobra versión 2
    n_cand, n_pist, n_final, n_val = (40, 60, 4, 200) if a.rapido else (300, 160, 10, 700)
    n_vecinos = 2 if a.rapido else 8
    if a.fuerte:
        n_cand, n_pist, n_final, n_val, n_vecinos = 400, 250, 14, 2000, 12
    rng = random.Random(2026)
    from bifurcacion_decidida import PARAMETROS
    candidatos = [("borde (actual)", {}), ("version 2", {}), ("decidida (actual)", dict(PARAMETROS))]
    candidatos += [(f"decidida #{i}", sortear(rng)) for i in range(n_cand)]
    t0 = time.time()
    with Pool(a.procesos) as pool:
        print(f"Fase 1: {len(candidatos)} maniobras x {n_pist} pistas...", flush=True)
        tab = evaluar(pool, candidatos, pistas(111, n_pist))
        orden = sorted(tab.items(), key=lambda kv: -kv[1]["puntaje"])
        for nom, d in orden[:8]:
            print(f"  {nom:20s} rama {d['rama']:.0%} (izq {d['rama_izq']:.0%}, der {d['rama_der']:.0%})  "
                  f"completadas {d['completadas']:.0%}  {d['params']}", flush=True)
        # fase 2: alrededor de los mejores
        mejores = [kv for kv in orden if kv[0].startswith("decidida")][:6]   # incluye la actual
        vecinos = []
        for j, (nom, d) in enumerate(mejores):
            for k in range(n_vecinos):
                p = dict(d["params"])
                for clave, (lo, hi) in ESPACIO.items():
                    if rng.random() < 0.4:
                        if isinstance(lo, float):
                            p[clave] = round(min(hi, max(lo, p[clave] + rng.gauss(0, 0.08))), 2)
                        else:
                            p[clave] = min(hi, max(lo, p[clave] + rng.randint(-3, 3)))
                vecinos.append((f"afinada {j}.{k}", p))
        print(f"Fase 2: {len(vecinos)} variantes de los mejores...", flush=True)
        tab2 = evaluar(pool, vecinos, pistas(111, n_pist))
        todos = {**tab, **tab2}
        finalistas = sorted([kv for kv in todos.items() if kv[0].startswith(("decidida", "afinada"))],
                            key=lambda kv: -kv[1]["puntaje"])[:n_final]
        finalistas = [(nom, d["params"]) for nom, d in finalistas]
        finalistas += [("borde (actual)", {}), ("version 2", {})]
        if not any(n == "decidida (actual)" for n, _ in finalistas):
            finalistas.append(("decidida (actual)", dict(PARAMETROS)))
        print(f"Fase 3: validación de {len(finalistas)} en {n_val} pistas nuevas...", flush=True)
        val = evaluar(pool, finalistas, pistas(999, n_val))
    orden = sorted(val.items(), key=lambda kv: -kv[1]["puntaje"])
    lineas = ["# Maniobra de bifurcación (como en la pista real)", "",
              f"Aviso con los sensores entre 2 cm antes y 20 cm después del inicio de la V, carro detenido, rama "
              f"sorteada; física sorteada (logs2 con giro más variable). Validación en {n_val} pistas nuevas. Tiempo {time.time() - t0:.0f} s.",
              "", "| Maniobra | Rama correcta | Izquierda | Derecha | Pistas completadas | Parámetros |",
              "| --- | --- | --- | --- | --- | --- |"]
    for nom, d in orden:
        lineas.append(f"| {nom} | {d['rama']:.0%} | {d['rama_izq']:.0%} | {d['rama_der']:.0%} | "
                      f"{d['completadas']:.0%} | {d['params']} |")
    texto = "\n".join(lineas)
    print(texto)
    os.makedirs(os.path.join(AQUI, carpeta), exist_ok=True)
    open(os.path.join(AQUI, carpeta, "RESUMEN.md"), "w", encoding="utf-8").write(texto + "\n")
    json.dump({k: v for k, v in orden}, open(os.path.join(AQUI, carpeta, "resultados.json"), "w",
                                             encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
