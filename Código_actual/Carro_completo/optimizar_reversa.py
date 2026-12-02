"""Entrenamiento enfocado en la REVERSA (01/12/2026): el usuario ve que la reversa es brusca y regresa demasiado.

En los registros reales del 01/12: el carro pierde la cinta, avanza ~5 pasos sin verla, frena y retrocede hasta
17-27 pasos; la reversa encuentra la cinta pero la inercia lo pasa de largo y vuelve a empezar. Aquí se busca el
conductor con un TOPE de reversa corto (max_reversa 4-12) y la regla de volver solo lo que avanzó a ciegas
(margen_reversa / razon_ciego), en el simulador realista con el freno calibrado a esas reversas (FRENO 0,6).
El puntaje castiga cada cm retrocedido y las reversas de más de 12 pasos.

    py optimizar_reversa.py            # ~40 min con 8 núcleos
    py optimizar_reversa.py --rapido
"""
import argparse, json, os, random, sys, time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import optimizar_realista as OR  # noqa: E402
import sim_realista as S  # noqa: E402

S.FRENO = 0.6          # calibrado con las reversas reales del 01/12 (media 10 pasos, 20 % llegan a 16+)
S.LARGA = 13           # reversa de más de 12 pasos = larga
COSTO_CM = 0.001       # castigo por cm retrocedido por vuelta

# margen_reversa > 0: la reversa dura lo que avanzó a ciegas x (V / V_REVERSA) + margen (la proporción física
# la pone el simulador y crear() en la Pi), con max_reversa como tope.
ESPACIO = dict(OR.ESPACIO, max_reversa=("ent", 4, 12), margen_reversa=("ent", 0, 6), espera_giro=("ent", 1, 3))


def _correr(args):
    params, semilla = args
    p = dict(params); eg = int(p.pop("espera_giro", 2))
    return S.correr(p, semilla, espera_giro=eg)


def puntaje(res):
    return S.puntaje(res) - COSTO_CM * sum(r["rev_cm"] for r in res) / len(res)


def evaluar(args):
    params, semillas = args
    res = [_correr((params, s)) for s in semillas]
    out = S.resumen(res); out["puntaje"] = round(puntaje(res), 4); out["params"] = params
    return out


def sortear(rng):
    return {k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)) for k, (t, a, b) in ESPACIO.items()}


def vecino(base, rng, fuerza):
    c = dict(base)
    for k, (t, a, b) in ESPACIO.items():
        if k not in c:
            c[k] = round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)
        c[k] = min(b, max(a, c[k]))
        if rng.random() < 0.35:
            if t == "real":
                c[k] = round(min(b, max(a, c[k] + rng.gauss(0, fuerza * (b - a)))), 3)
            else:
                paso = max(1, round(fuerza * (b - a)))
                c[k] = min(b, max(a, c[k] + rng.randint(-paso, paso)))
    return c


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--rapido", action="store_true")
    a = ap.parse_args()
    N1, P1, K2, N2, P2, K3, P3 = (40, 8, 4, 3, 16, 4, 40) if a.rapido else (2000, 40, 30, 10, 150, 10, 1500)
    carpeta = os.path.join(AQUI, "pruebas_reversa"); os.makedirs(carpeta, exist_ok=True)
    rng = random.Random(1201)
    actual = dict(S.conductor_actual(), espera_giro=2)
    actual.setdefault("margen_reversa", 0)
    manos = {"ACTUAL (tope 17)": actual}
    for tope in (6, 8, 10, 12):
        manos[f"actual con tope {tope}"] = dict(actual, max_reversa=tope)
    for m in (1, 2, 4):
        manos[f"tope 12, volver lo avanzado +{m}"] = dict(actual, max_reversa=12, margen_reversa=m)
    A = list(range(110000, 110000 + P1)); B = list(range(120000, 120000 + P2)); V = list(range(140000, 140000 + P3))
    t0 = time.time()
    with Pool(os.cpu_count()) as pool:
        base = [dict(m, max_reversa=min(12, m["max_reversa"])) for m in manos.values()]
        cands = base + [vecino(rng.choice(base), rng, 0.15) for _ in range(N1 // 2)] + [sortear(rng) for _ in range(N1 - N1 // 2)]
        print(f"Fase 1: {len(cands)} x {P1}", flush=True)
        r1 = []
        for i, r in enumerate(pool.imap_unordered(evaluar, [(c, A) for c in cands], chunksize=8), 1):
            r1.append(r)
            if i % 250 == 0:
                m = max(r1, key=lambda x: x["puntaje"])
                print(f"  {i}/{len(cands)} mejor {m['puntaje']} completa {m['completa']:.2f} rev {m['rev_media']:.1f}"
                      f" cm {m['rev_cm_vuelta']:.0f} ({time.time() - t0:.0f} s)", flush=True)
        r1.sort(key=lambda x: -x["puntaje"])
        sem = [x["params"] for x in r1[:K2]]
        c2 = sem + [vecino(s, rng, 0.08) for s in sem for _ in range(N2)]
        print(f"Fase 2: {len(c2)} x {P2} ({time.time() - t0:.0f} s)", flush=True)
        r2 = sorted(pool.map(evaluar, [(c, B) for c in c2], chunksize=2), key=lambda x: -x["puntaje"])
        fin = []
        for x in r2:
            if x["params"] not in fin:
                fin.append(x["params"])
            if len(fin) >= K3:
                break
        nombres = ["finalista"] * len(fin) + list(manos)
        fin += list(manos.values())
        print(f"Fase 3: {len(fin)} x {P3} ({time.time() - t0:.0f} s)", flush=True)
        r3 = pool.map(evaluar, [(c, V) for c in fin])
    for n, r in zip(nombres, r3):
        r["nombre"] = n
    r3.sort(key=lambda x: -x["puntaje"])
    json.dump(dict(fase3=r3, segundos=round(time.time() - t0)), open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)
    lin = ["# Conductor con reversa corta (simulador realista, freno calibrado)", "",
           f"Validación en {P3} vueltas nuevas. {time.time() - t0:.0f} s.", "",
           "| Conductor | Puntaje | Completa | Pasos | Reversa | Media rev | Rev 16+ | cm atrás/vuelta | Atascos | Cruces/100 |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in r3:
        lin.append(f"| {r['nombre']} | {r['puntaje']} | {r['completa']:.0%} | {r['pasos']:.0f} | {r['reversa']:.0%} | "
                   f"{r['rev_media']:.1f} | {r['rev_tope']:.0%} | {r['rev_cm_vuelta']:.0f} | {r['atascos']:.2f} | {r['cruces_100']:.1f} |")
    lin += ["", "Mejor:", "", "```", json.dumps(r3[0]["params"], indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    print("\n".join(lin))


if __name__ == "__main__":
    main()
