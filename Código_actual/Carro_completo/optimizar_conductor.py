"""Busca los mejores parámetros del conductor predictivo con muchísimas simulaciones.

    py optimizar_conductor.py              # búsqueda completa (tarda ~1-2 horas con 8 núcleos)
    py optimizar_conductor.py --rapido     # versión corta para probar

En cada pista, la física del carro se sortea dentro de lo que se vio en los registros reales del
29/11/2026: inercia del motor (las ráfagas cortas casi no lo mueven), giro a la derecha más débil,
sensores con caída más gradual, velocidad y tiempos del motor de dirección variables, y el carro
puede alejarse hasta 25 cm de la cinta y volver. Así el conductor que gana es el que funciona en
TODO ese rango, no solo con un valor exacto.

Fases:
  1. Búsqueda al azar: muchos candidatos, cada uno en un grupo fijo de pistas (A).
  2. Refinamiento: los mejores, con variaciones pequeñas, en más pistas (B).
  3. Validación: los finalistas y el conductor actual en pistas que nunca vieron (C).
Resultado en pruebas_optimizacion/: resultados.json y RESUMEN.md.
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

# --- Física sorteada por pista (rangos basados en los registros reales) ---
PERFIL_ORIGINAL = dict(
    tau=(0.10, 0.35),        # inercia del motor de tracción, s
    sig=(0.004, 0.009),      # caída del sensor, m
    der=(0.60, 1.00),        # el tope a la derecha es esta fracción del de la izquierda
    v=(0.80, 1.20),          # velocidad adelante (fracción de V)
    v_rev=(0.80, 1.20),      # velocidad en reversa (fracción de V_REVERSA)
    dmax=(0.90, 1.10),       # ángulo máximo (fracción)
    t_dir=(0.6, 2.0),        # tiempos del motor de dirección (fracción)
    ruido=(0.02, 0.05),
)
# Perfil 'logs2' (29/11/2026, 6 corridas con golpe de dirección al 65 %): en las curvas a la derecha
# sigue el borde al tope y aun así la pierde por fuera, ida y vuelta decenas de veces -> gira bastante
# menos a la derecha, inercia y lecturas graduales (muchas entre 0,3 y 0,7).
PERFIL_LOGS2 = dict(PERFIL_ORIGINAL, tau=(0.15, 0.40), sig=(0.005, 0.010), der=(0.40, 0.85))
PERFILES = dict(original=PERFIL_ORIGINAL, logs2=PERFIL_LOGS2)
RANGOS_FISICA = PERFIL_ORIGINAL
OFF_MAX_REAL = 0.25          # el carro real puede alejarse más que en el simulador original

# --- Parámetros del conductor que se buscan (en PASOS de 50 ms) ---
ESPACIO = dict(
    u_e=("real", 0.05, 0.25),
    umbral=("real", 0.25, 0.60),
    kd=("real", 0.0, 0.6),
    busqueda=("ent", 0, 6),
    pasos_agudo=("ent", 0, 5),
    pasos_tope=("ent", 0, 5),
    hueco=("ent", 0, 4),
    voltear=("ent", 0, 20),
    prep=("ent", 0, 2),
    prep_max=("ent", 1, 5),
    escalar=("ent", 0, 4),
    rev_fuerte=("ent", 2, 10),
    girar_fuerte=("ent", 2, 12),
    max_reversa=("ent", 15, 60),
    salir_otro=("ent", 1, 3),
    max_girar=("ent", 20, 80),
    min_reversa=("ent", 0, 3),
    min_girar=("ent", 0, 3),
    extra_reversa=("ent", 0, 2),
    salir_girar=("ent", 0, 2),
    lado_visto=("ent", 0, 2),
)
# pistas: la real se parece a "foto" (octágono con esquinas de 45° y bifurcaciones)
MEZCLA = (("foto", 0.5), ("curvas", 0.2), ("esquinas", 0.2), ("mixta", 0.1))


def actuales():
    """Parámetros del conductor que tiene hoy el ESP32 (en pasos)."""
    import conductor_predictivo as CP
    c = CP.crear("predictivo")                 # incluye los valores por defecto de la clase
    return {k: getattr(c, k) for k in ESPACIO}


def sortear(rng):
    c = {}
    for k, (tipo, a, b) in ESPACIO.items():
        c[k] = round(rng.uniform(a, b), 3) if tipo == "real" else rng.randint(a, b)
    return c


def vecino(base, rng, fuerza=0.25):
    c = dict(base)
    for k, (tipo, a, b) in ESPACIO.items():
        if rng.random() < 0.35:
            if tipo == "real":
                c[k] = round(min(b, max(a, c[k] + rng.gauss(0, fuerza * (b - a)))), 3)
            else:
                paso = max(1, round(fuerza * (b - a)))
                c[k] = min(b, max(a, c[k] + rng.randint(-paso, paso)))
    return c


def lista_pistas(semilla, n):
    rng = random.Random(semilla)
    tipos = [t for t, w in MEZCLA for _ in range(round(w * 100))]
    return [(rng.choice(tipos), rng.randrange(10 ** 9)) for _ in range(n)]


# ---------------------------------------------------------------- evaluación (en cada proceso)
def _preparar_proceso(perfil="original"):
    global RANGOS_FISICA
    RANGOS_FISICA = PERFILES[perfil]
    C.OFF_MAX = OFF_MAX_REAL
    C.TAU_MOTOR = 0.2


def correr_pista(params, tipo, semilla):
    import simulador
    import conductor_predictivo as CP
    from comun import ConductorConBifurcacion
    rng = random.Random(semilla * 7 + 1)
    f = {k: rng.uniform(a, b) for k, (a, b) in RANGOS_FISICA.items()}
    env = simulador.Env(semilla, aleatorio=False, pista=tipo)
    C.TAU_MOTOR = f["tau"]
    env.reset()
    # física sorteada para esta pista
    env.v_ad = C.V * f["v"]; env.v_at = C.V_REVERSA * f["v_rev"]
    env.dmax = math.radians(C.DMAX_GRADOS) * f["dmax"]; env.dmax_der = env.dmax * f["der"]
    env.sig = f["sig"]; env.ruido = f["ruido"]
    env.t_tope = C.T_DIRECCION_TOPE * f["t_dir"]; env.t_centro = C.T_DIRECCION_CENTRO * f["t_dir"]
    l, r = env._sense(); env.perc.reiniciar(l, r)
    pol = ConductorConBifurcacion(CP.ConductorPredictivo(**params, razon_ciego=C.V / C.V_REVERSA),
                                  int(C.BIF_SEG / C.DT))
    pol.reiniciar()
    done = ok = False
    while not done:
        a = pol(env.perc)
        _, _, done, ok = env.step(a)
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif)
    avance = env.idx / len(env.tr)
    return ok, avance, env.t


def puntaje(resultados):
    """1 por pista completada (+ hasta 0,3 si fue rápida); si no, la mitad de lo que avanzó."""
    s = 0.0
    for ok, avance, pasos in resultados:
        s += (1 + 0.3 * max(0.0, 1 - pasos / 2500)) if ok else 0.5 * avance
    return s / len(resultados)


def evaluar(args):
    params, pistas = args
    res = [correr_pista(params, t, s) for t, s in pistas]
    return dict(params=params, puntaje=round(puntaje(res), 4),
                completadas=round(sum(r[0] for r in res) / len(res), 3),
                avance=round(sum(r[1] for r in res) / len(res), 3),
                pasos=round(sum(r[2] for r in res if r[0]) / max(1, sum(r[0] for r in res))))


def evaluar_por_tipo(args):
    params, pistas = args
    por = {}
    for t, s in pistas:
        por.setdefault(t, []).append(correr_pista(params, t, s))
    return {t: dict(completadas=round(sum(r[0] for r in v) / len(v), 3), n=len(v)) for t, v in por.items()}


# ---------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    ap.add_argument("--procesos", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--perfil", choices=list(PERFILES), default="original")
    ap.add_argument("--carpeta", default="pruebas_optimizacion")
    ap.add_argument("--potente", action="store_true", help="~210.000 pistas (~70 min con 8 núcleos)")
    a = ap.parse_args()
    # N1 candidatos x P1 pistas | K2 semillas x N2 vecinos x P2 | K2B x N2B vecinos finos x P2B | K3 finalistas x P3
    if a.rapido:
        N1, P1, K2, N2, P2, K2B, N2B, P2B, K3, P3 = 40, 16, 6, 3, 30, 3, 3, 30, 3, 40
    elif a.potente:
        N1, P1, K2, N2, P2, K2B, N2B, P2B, K3, P3 = 3000, 40, 40, 10, 120, 12, 14, 160, 6, 800
    else:
        N1, P1, K2, N2, P2, K2B, N2B, P2B, K3, P3 = 2000, 48, 30, 10, 150, 0, 0, 0, 8, 600

    global RANGOS_FISICA
    RANGOS_FISICA = PERFILES[a.perfil]
    carpeta = os.path.join(AQUI, a.carpeta); os.makedirs(carpeta, exist_ok=True)
    rng = random.Random(2026)
    base = actuales()
    A, B, Cv = lista_pistas(1, P1), lista_pistas(2, P2), lista_pistas(3, P3)
    B2 = lista_pistas(4, P2B) if P2B else []
    t0 = time.time()
    with Pool(a.procesos, initializer=_preparar_proceso, initargs=(a.perfil,)) as pool:
        # Fase 1: búsqueda al azar (+ el actual y vecinos suyos)
        cands = [base] + [vecino(base, rng, 0.15) for _ in range(N1 // 5)] + [sortear(rng) for _ in range(N1 - N1 // 5 - 1)]
        print(f"Fase 1: {len(cands)} candidatos x {P1} pistas...", flush=True)
        r1 = []
        for i, r in enumerate(pool.imap_unordered(evaluar, [(c, A) for c in cands]), 1):
            r1.append(r)
            if i % 50 == 0:
                mejor = max(r1, key=lambda x: x["puntaje"])
                print(f"  {i}/{len(cands)}  mejor hasta ahora: puntaje {mejor['puntaje']}  completadas {mejor['completadas']}"
                      f"  ({time.time() - t0:.0f} s)", flush=True)
        r1.sort(key=lambda x: -x["puntaje"])
        json.dump(r1, open(os.path.join(carpeta, "fase1.json"), "w"), indent=1)

        # Fase 2: refinamiento de los mejores
        semillas = [x["params"] for x in r1[:K2]]
        cands2 = list(semillas) + [vecino(s, rng, 0.12) for s in semillas for _ in range(N2)]
        print(f"Fase 2: {len(cands2)} candidatos x {P2} pistas...", flush=True)
        r2 = list(pool.imap_unordered(evaluar, [(c, B) for c in cands2]))
        r2.sort(key=lambda x: -x["puntaje"])
        json.dump(r2, open(os.path.join(carpeta, "fase2.json"), "w"), indent=1)

        # Fase 2b: afinado fino alrededor de los mejores, en otro grupo de pistas
        r2b = []
        if K2B:
            semillas_b = [x["params"] for x in r2[:K2B]]
            cands2b = list(semillas_b) + [vecino(s_, rng, 0.06) for s_ in semillas_b for _ in range(N2B)]
            print(f"Fase 2b: {len(cands2b)} candidatos x {P2B} pistas ({time.time() - t0:.0f} s)...", flush=True)
            r2b = list(pool.imap_unordered(evaluar, [(c, B2) for c in cands2b]))
            r2b.sort(key=lambda x: -x["puntaje"])
            json.dump(r2b, open(os.path.join(carpeta, "fase2b.json"), "w"), indent=1)

        # Fase 3: validación en pistas nuevas, contra el actual
        finalistas = []
        for x in r2[:K3] + r2b[:K3]:
            if x["params"] not in finalistas:
                finalistas.append(x["params"])
        if base not in finalistas:
            finalistas.append(base)
        print(f"Fase 3: {len(finalistas)} finalistas x {P3} pistas nuevas...", flush=True)
        r3 = pool.map(evaluar, [(c, Cv) for c in finalistas])
        tipos = pool.map(evaluar_por_tipo, [(c, Cv) for c in finalistas])
    for r, t in zip(r3, tipos):
        r["por_tipo"] = t; r["es_actual"] = r["params"] == base
    r3.sort(key=lambda x: -x["puntaje"])
    json.dump(dict(fase3=r3, rangos_fisica=RANGOS_FISICA, mezcla=MEZCLA, segundos=round(time.time() - t0)),
              open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)

    actual = next(x for x in r3 if x["es_actual"])
    mejor = r3[0]
    lineas = ["# Optimización del conductor predictivo", "",
              f"Perfil de física: {a.perfil}. {len(cands)} + {len(cands2)} + {len(r2b)} candidatos; validación en {P3} pistas nuevas con física sorteada "
              f"(inercia {RANGOS_FISICA['tau']} s, giro derecho x{RANGOS_FISICA['der']}, sensor "
              f"{RANGOS_FISICA['sig']} m...). Tiempo: {time.time() - t0:.0f} s.", "",
              "| Conductor | Puntaje | Completadas | Avance | Pasos al completar | foto | curvas | esquinas | mixta |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in r3:
        pt = x["por_tipo"]
        nombre = "ACTUAL" if x["es_actual"] else ("MEJOR" if x is mejor else "finalista")
        lineas.append(f"| {nombre} | {x['puntaje']} | {x['completadas']:.0%} | {x['avance']:.0%} | {x['pasos']} | "
                      + " | ".join(f"{pt.get(t, {}).get('completadas', 0):.0%}" for t in ("foto", "curvas", "esquinas", "mixta"))
                      + " |")
    lineas += ["", "Parámetros del mejor (pasos de 50 ms):", "", "```", json.dumps(mejor["params"], indent=1), "```",
               "", "Parámetros del actual:", "", "```", json.dumps(actual["params"], indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lineas))
    print("\n".join(lineas))


if __name__ == "__main__":
    main()
