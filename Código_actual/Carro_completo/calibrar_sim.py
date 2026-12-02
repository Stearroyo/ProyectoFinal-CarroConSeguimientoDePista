"""Recalibra los rangos de la física del simulador (sim_realista.REAL) para que la conducción simulada se parezca a las
corridas REALES (TAREA_DESKTOP 01/12 ~16:00: corridas #10, #11 y #12, sensores arreglados y calibración de las 14:51).

    py calibrar_sim.py                 # ~2-4 min en la GPU (sim_gpu.py)
    py calibrar_sim.py --rapido

Compara 4 cifras con el conductor y la V ACTUALES (aviso de la V medido, el carro para): % de pasos en reversa, % en la
pausa de giro ("girando-quieto"), pérdidas de la cinta cada 100 pasos siguiéndola y atascos por minuto (3 s sin avanzar
5 cm). Prueba escalas sobre los rangos de REAL (vibración, corrimiento del sensor, motor que se pega, inercia, fricción,
velocidades, golpes) y guarda las mejores en pruebas_calibracion/. NO cambia sim_realista.py: eso se hace a mano con el
mejor resultado (y después `py sim_gpu.py --verificar`).
"""
import argparse, json, os, random, sys, time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import config_carro as C  # noqa: E402
import entrenar_todo as E  # noqa: E402
import sim_realista as S  # noqa: E402
import sim_gpu  # noqa: E402

# lo REAL (registros_pi #10, #11, #12; atascos sin los frenos del azul: 30 en 7,6 min)
OBJETIVO = dict(reversa=0.346, pausa=0.165, perdidas=14.5, atascos_min=3.9)
ESCALA = dict(reversa=0.02, pausa=0.02, perdidas=1.5, atascos_min=0.4)     # cuánto error "vale 1"
# (parámetro de REAL, escala mínima, escala máxima) que se multiplica a los dos extremos del rango
PERILLAS = [("vibra", 0.4, 1.2), ("corre", 0.4, 2.0), ("pega", 0.5, 3.5), ("tau", 0.8, 2.2), ("friccion", 0.5, 3.0),
            ("v", 0.85, 1.1), ("v_rev", 0.85, 1.1), ("golpe", 0.5, 2.5), ("golpe_grande", 0.5, 3.0), ("patina", 0.9, 1.0)]
TOPE = dict(pega=0.9, patina=1.0)


def rangos_con(esc):
    r = dict(S.REAL)
    for k, f in esc.items():
        a, b = S.REAL[k]
        r[k] = (round(min(TOPE.get(k, 99), a * f), 4), round(min(TOPE.get(k, 99), b * f), 4))
    return r


def medir(res):
    sm = lambda k: sum(r[k] for r in res)
    P = sm("pasos")
    return dict(reversa=sm("pasos_rev") / P, pausa=sm("pasos_pausa") / P,
                perdidas=100 * sm("perdidas") / max(1, sm("seguir")), atascos_min=sm("atascos") / (P * C.DT / 60),
                completa=sm("ok") / len(res))


def error(m):
    return sum(((m[k] - OBJETIVO[k]) / ESCALA[k]) ** 2 for k in OBJETIVO)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--rapido", action="store_true"); a = ap.parse_args()
    N, P, K, P2 = (12, 60, 3, 150) if a.rapido else (240, 300, 12, 1500)
    E.poner_sim()
    actual = dict(S.conductor_actual(), espera_giro=C.ESPERA_GIRO)
    rng = random.Random(1612)
    cands = [{}] + [{k: round(rng.uniform(lo, hi), 3) for k, lo, hi in PERILLAS} for _ in range(N - 1)]
    t0 = time.time(); carpeta = os.path.join(AQUI, "pruebas_calibracion"); os.makedirs(carpeta, exist_ok=True)
    with Pool(os.cpu_count()) as pool:
        sems = list(range(21_000_000, 21_000_000 + P))
        r1 = []
        for i, esc in enumerate(cands):
            salida, datos = sim_gpu.correr_crudo([actual], sems, rangos_con(esc), pool)
            m = medir(sim_gpu.a_dicts(salida[0], datos)); r1.append((error(m), esc, m))
            sim_gpu._cache.clear()
            if (i + 1) % 20 == 0:
                print(f"  {i + 1}/{len(cands)} mejor error {min(x[0] for x in r1):.2f} ({time.time() - t0:.0f} s)", flush=True)
        r1.sort(key=lambda x: x[0])
        fin = [{}] + [x[1] for x in r1[:K] if x[1]]
        sems2 = list(range(22_000_000, 22_000_000 + P2))
        r2 = []
        for esc in fin:
            salida, datos = sim_gpu.correr_crudo([actual], sems2, rangos_con(esc), pool)
            m = medir(sim_gpu.a_dicts(salida[0], datos)); r2.append((error(m), esc, m))
            sim_gpu._cache.clear()
    r2.sort(key=lambda x: x[0])
    lin = ["# Calibración del simulador con las corridas reales #10-#12", "",
           f"Conductor y V actuales, V medida. Validación {P2} vueltas nuevas. {time.time() - t0:.0f} s.", "",
           "| Error | Reversa | Pausa de giro | Pérdidas/100 | Atascos/min | Completa | Escalas sobre REAL |",
           "| --- | --- | --- | --- | --- | --- | --- |",
           f"| REAL | {OBJETIVO['reversa']:.1%} | {OBJETIVO['pausa']:.1%} | {OBJETIVO['perdidas']:.1f} | "
           f"{OBJETIVO['atascos_min']:.2f} | - | (corridas #10-#12) |"]
    for err, esc, m in r2:
        lin.append(f"| {err:.2f} | {m['reversa']:.1%} | {m['pausa']:.1%} | {m['perdidas']:.1f} | {m['atascos_min']:.2f} | "
                   f"{m['completa']:.1%} | {'(REAL actual)' if not esc else json.dumps(esc)} |")
    lin += ["", "Mejor (rangos resultantes):", "", "```", json.dumps(rangos_con(r2[0][1]), indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    json.dump([dict(error=e, escalas=x, medida=m) for e, x, m in r2], open(os.path.join(carpeta, "resultados.json"), "w"),
              indent=1)
    print("\n".join(lin))


if __name__ == "__main__":
    main()
