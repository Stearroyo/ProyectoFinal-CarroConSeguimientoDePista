"""Entrenamiento del conductor en el SIMULADOR REALISTA (sim_realista.py), noche del 30/11/2026.

    py optimizar_realista.py              # ~1 hora con 8 núcleos
    py optimizar_realista.py --rapido     # para probar

Busca los parámetros del conductor predictivo (los de optimizar_pista_real.ESPACIO + lado_ultimo) y también
ESPERA_GIRO (cuántos pasos frena girando las ruedas antes de cambiar de sentido). El puntaje premia completar
rápido y castiga la reversa, las reversas largas (>30 pasos), los atascos (3 s sin avanzar 5 cm) y los cruces
bruscos de la cinta (zigzag). Resultado en pruebas_realista/: resultados.json y RESUMEN.md.
"""
import argparse
import json
import os
import random
import sys
import time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import optimizar_pista_real as O  # noqa: E402
import sim_realista as S  # noqa: E402

ESPACIO = dict(O.ESPACIO, lado_ultimo=("real", 0.0, 0.3), espera_giro=("ent", 0, 5))


def _correr(args):
    params, semilla = args
    p = dict(params); eg = int(p.pop("espera_giro", S.ESPERA_GIRO))
    return S.correr(p, semilla, espera_giro=eg)


def evaluar(args):
    params, semillas = args
    res = [_correr((params, s)) for s in semillas]
    out = S.resumen(res); out["puntaje"] = round(S.puntaje(res), 4); out["params"] = params
    return out


def sortear(rng):
    return {k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)) for k, (t, a, b) in ESPACIO.items()}


def vecino(base, rng, fuerza):
    c = dict(base)
    for k, (t, a, b) in ESPACIO.items():
        if k not in c:
            c[k] = round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)
        if rng.random() < 0.35:
            if t == "real":
                c[k] = round(min(b, max(a, c[k] + rng.gauss(0, fuerza * (b - a)))), 3)
            else:
                paso = max(1, round(fuerza * (b - a)))
                c[k] = min(b, max(a, c[k] + rng.randint(-paso, paso)))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    ap.add_argument("--carpeta", default="pruebas_realista")
    a = ap.parse_args()
    if a.rapido:
        N1, P1, K2, N2, P2, K2B, N2B, K3, P3 = 60, 10, 5, 4, 20, 3, 3, 4, 40
    else:
        N1, P1, K2, N2, P2, K2B, N2B, K3, P3 = 6000, 40, 40, 12, 150, 10, 15, 15, 1000
    carpeta = os.path.join(AQUI, a.carpeta); os.makedirs(carpeta, exist_ok=True)
    rng = random.Random(2031)
    base = dict(S.conductor_actual(), espera_giro=S.ESPERA_GIRO)
    manos = {
        "sin pausa de giro": dict(base, espera_giro=0),
        "pausa 5": dict(base, espera_giro=5),
        "giro al tope (sin pulsos)": dict(base, pulso_e=0.0, kd=0.43),
    }
    A = list(range(10000, 10000 + P1)); B = list(range(20000, 20000 + P2)); B2 = list(range(30000, 30000 + P2))
    V = list(range(40000, 40000 + P3))
    t0 = time.time()
    with Pool(os.cpu_count()) as pool:
        cands = [base, *manos.values()] + [vecino(base, rng, 0.15) for _ in range(N1 // 3)] \
            + [sortear(rng) for _ in range(N1 - N1 // 3)]
        print(f"Fase 1: {len(cands)} candidatos x {P1} vueltas", flush=True)
        r1 = []
        for i, r in enumerate(pool.imap_unordered(evaluar, [(c, A) for c in cands], chunksize=8), 1):
            r1.append(r)
            if i % 500 == 0:
                m = max(r1, key=lambda x: x["puntaje"])
                print(f"  {i}/{len(cands)} mejor {m['puntaje']} completa {m['completa']:.2f} cruces {m['cruces_100']:.1f}"
                      f" ({time.time() - t0:.0f} s)", flush=True)
        r1.sort(key=lambda x: -x["puntaje"])
        json.dump(r1[:200], open(os.path.join(carpeta, "fase1.json"), "w"), indent=1)
        sem = [x["params"] for x in r1[:K2]]
        c2 = sem + [vecino(s, rng, 0.10) for s in sem for _ in range(N2)]
        print(f"Fase 2: {len(c2)} x {P2} ({time.time() - t0:.0f} s)", flush=True)
        r2 = sorted(pool.map(evaluar, [(c, B) for c in c2], chunksize=2), key=lambda x: -x["puntaje"])
        sem = [x["params"] for x in r2[:K2B]]
        c2b = sem + [vecino(s, rng, 0.05) for s in sem for _ in range(N2B)]
        print(f"Fase 2b: {len(c2b)} x {P2} ({time.time() - t0:.0f} s)", flush=True)
        r2b = sorted(pool.map(evaluar, [(c, B2) for c in c2b], chunksize=2), key=lambda x: -x["puntaje"])
        fin = []
        for x in r2[:K3] + r2b[:K3]:
            if x["params"] not in fin:
                fin.append(x["params"])
        nombres = ["finalista"] * len(fin) + ["ACTUAL"] + list(manos)
        fin += [base, *manos.values()]
        print(f"Fase 3: {len(fin)} x {P3} vueltas nuevas ({time.time() - t0:.0f} s)", flush=True)
        r3 = pool.map(evaluar, [(c, V) for c in fin])
    for n, r in zip(nombres, r3):
        r["nombre"] = n
    r3.sort(key=lambda x: -x["puntaje"])
    json.dump(dict(fase3=r3, segundos=round(time.time() - t0)), open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)
    lin = ["# Conductor en el simulador realista", "", f"Validación en {P3} vueltas nuevas. {time.time() - t0:.0f} s.", "",
           "| Conductor | Puntaje | Completa | Pasos | Reversa | Largas | Atascos | Pérdidas/100 | Cruces/100 | Rama |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in r3:
        lin.append(f"| {r['nombre']} | {r['puntaje']} | {r['completa']:.0%} | {r['pasos']:.0f} | {r['reversa']:.0%} | "
                   f"{r['largas']:.2f} | {r['atascos']:.2f} | {r['perdidas_100']:.1f} | {r['cruces_100']:.1f} | {r['rama']:.0%} |")
    lin += ["", "Mejor:", "", "```", json.dumps(r3[0]["params"], indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    print("\n".join(lin))


if __name__ == "__main__":
    main()
