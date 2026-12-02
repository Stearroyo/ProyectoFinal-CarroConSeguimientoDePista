"""Busca los mejores parámetros del conductor predictivo en una copia de la PISTA REAL (foto del 30/11/2026).

    py optimizar_pista_real.py              # búsqueda completa (~20-30 min con 8 núcleos)
    py optimizar_pista_real.py --rapido     # versión corta para probar
    py optimizar_pista_real.py --comparar   # solo compara el actual con unas variantes a mano

La pista (medida en la foto, ~2,2 mm por píxel): octágono recorrido en sentido HORARIO, así que las 8
esquinas son de 45° a la DERECHA (el lado al que el carro gira peor), con lados de 0,58 a 0,80 m y la
bifurcación en V en el lado izquierdo (ramas separadas ~16 cm, tramo paralelo ~30 cm, cada rama sale a
~45°). Cada pista varía los largos ±10 % y los ángulos ±5°.

La física se sortea en cada pista dentro de lo que se vio en las corridas reales del 30/11/2026: giro a la
derecha más débil ("Sostén a la derecha" en 0), inercia del motor, reversa a PWM 110-120 y avance a
120-130, lecturas graduales. El carro puede alejarse hasta 25 cm de la cinta (la pista es un tablero blanco).

Puntaje: 1 por vuelta completada + hasta 0,5 si fue rápida, menos un castigo por el % de reversa (se pidió
que retroceda menos); si no completa, la mitad de lo que avanzó.
Resultado en pruebas_pista_real/: resultados.json y RESUMEN.md.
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

FISICA = dict(
    tau=(0.15, 0.50),        # inercia del motor de tracción, s (ronda 4: hasta 0,5, el carro real se pega)
    sig=(0.005, 0.010),      # caída del sensor, m
    # (ronda 3, 30/11/2026 tarde) ajustes actuales del ESP32: avance 130, reversa 130, "Sostén a la derecha" 70
    # (ronda 4) golpe 75 %, sostén 75 %, sostén a la derecha 90 %, extra con ruedas giradas 40
    der=(0.65, 1.00),        # el tope a la derecha es esta fracción del de la izquierda
    v=(1.00, 1.15),          # adelante (fracción de V): PWM 130
    v_rev=(1.00, 1.25),      # reversa (fracción de V_REVERSA): PWM 130
    dmax=(0.90, 1.10),
    t_dir=(0.6, 2.0),
    ruido=(0.02, 0.05),
)
OFF_MAX_REAL = 0.25
CASTIGO_REVERSA = 0.8        # puntaje -= esto x fracción de pasos en reversa (si completa)
# (ronda 4, pedido: "se pierde en la curva porque hace demasiada reversa") castigo por cada reversa seguida de más
# de REVERSA_LARGA pasos (~35 cm a PWM 130): esas son las que lo devuelven por completo
REVERSA_LARGA = 30
CASTIGO_LARGA = 0.08
# (ronda 4, pedido: "avanza y reversa y vuelve al mismo lugar, que no pase nunca") ATASCO = ATASCO_PASOS pasos
# (3 s) en que el carro no avanzó ni ATASCO_M por la pista. Se castiga fuerte cada uno.
ATASCO_PASOS = 60
ATASCO_M = 0.05
CASTIGO_ATASCO = 0.15

ESPACIO = dict(
    u_e=("real", 0.08, 0.40),
    umbral=("real", 0.25, 0.60),
    kd=("real", 0.0, 0.8),
    busqueda=("ent", 0, 14),
    pasos_agudo=("ent", 0, 5),
    pasos_tope=("ent", 0, 8),
    hueco=("ent", 0, 4),
    voltear=("ent", 0, 25),
    prep=("ent", 0, 2),
    prep_max=("ent", 1, 6),
    escalar=("ent", 0, 5),
    rev_fuerte=("ent", 0, 12),
    girar_fuerte=("ent", 0, 14),
    max_reversa=("ent", 10, 50),
    salir_otro=("ent", 1, 4),
    max_girar=("ent", 15, 80),
    min_reversa=("ent", 0, 4),
    min_girar=("ent", 0, 4),
    extra_reversa=("ent", 0, 3),
    salir_girar=("ent", 0, 2),
    lado_visto=("ent", 0, 2),
    otro_e=("real", 0.0, 0.35),
    girar_visto=("ent", 0, 8),
    lado_cruce=("real", 0.0, 0.25),
    atras_recto=("ent", 0, 3),
    pulso_e=("real", 0.0, 0.6),
    pulso_n=("ent", 2, 3),
    contra_de=("real", 0.0, 0.3),
    inercia=("ent", 0, 8),
    inercia_ad=("ent", 0, 3),
    ver_min=("real", 0.0, 0.5),
    pico_min=("real", 0.0, 0.3),
    escalar_crece=("ent", 0, 6),
)


# ---------------------------------------------------------------- la pista
def pista_real(rng):
    from probar_predictivo import Constructor
    # (01/12/2026 ~15:00, desktop) V MEDIDA por la usuaria (TAREA_DESKTOP "PRIORIDAD AHORA"): tramos inclinados de
    # ~12 cm a ~42° del tronco (V de 84°), lados paralelos de 30 cm separados 16 cm (centro a centro). Con ancho 0,16 y
    # 42°: (0,16 / 2) / sin(42°) = 0,120 m de tramo inclinado. Antes: 90°, 14-18 cm, 27-33 cm.
    C.BIF_ANGULO_GRADOS = 84
    C.BIF_ANCHO_MIN, C.BIF_ANCHO_MAX = 0.15, 0.17
    C.BIF_LARGO_MIN, C.BIF_LARGO_MAX = 0.28, 0.32
    u = lambda x: x * rng.uniform(0.9, 1.1)
    D = -1                                     # esquinas a la derecha (sentido horario)
    k = Constructor(rng)
    k.recta(u(0.64))                           # arriba (con el rojo)
    for largo in (0.64, 0.64, 0.68, 0.80, 0.72):   # diag. arriba-der, derecha, diag. abajo-der, abajo, diag. abajo-izq
        k.esquina(45, D).recta(u(largo))
    # lado izquierdo: esquina de 45° a la DERECHA y tronco RECTO de ~0,40 m antes de la división (0,30 aquí + 0,10 que
    # pone bifurcacion()), V, salida. (01/12 ~18:00: foto de la entrada a la V, "recta ~40 cm"; antes 0,22 + 0,10)
    k.esquina(45, D).recta(u(0.30))
    k.bifurcacion(fin=u(0.22))
    k.esquina(45, D).recta(u(0.58))            # diag. arriba-izq
    k.esquina(45, D).recta(u(0.60))            # otra vez arriba: fin
    return k.pista()


# ---------------------------------------------------------------- una corrida
def correr(params, semilla, fisica=None, devolver_env=False):
    import simulador
    import conductor_predictivo as CP
    from bifurcacion_decidida import ConductorBifurcacionDecidida
    from comun import ACTIONS
    rng = random.Random(semilla * 7 + 1)
    f = fisica or {k: rng.uniform(a, b) for k, (a, b) in FISICA.items()}
    env = simulador.Env(semilla, aleatorio=False)
    C.TAU_MOTOR = f["tau"]
    env.reset(pista=pista_real(random.Random(semilla * 13 + 5)))
    env.v_ad = C.V * f["v"]; env.v_at = C.V_REVERSA * f["v_rev"]
    env.dmax = math.radians(C.DMAX_GRADOS) * f["dmax"]; env.dmax_der = env.dmax * f["der"]
    env.sig = f["sig"]; env.ruido = f["ruido"]
    env.t_tope = C.T_DIRECCION_TOPE * f["t_dir"]; env.t_centro = C.T_DIRECCION_CENTRO * f["t_dir"]
    l, r = env._sense(); env.perc.reiniciar(l, r)
    pol = ConductorBifurcacionDecidida(CP.ConductorPredictivo(**params, razon_ciego=C.V / C.V_REVERSA))
    pol.reiniciar()
    done = ok = False; rev = 0; seguidas = 0; largas = 0; atascos = 0; ref_idx = env.idx; ref_t = 0
    while not done:
        a = pol(env.perc)
        atras = ACTIONS[a][0] < 0
        rev += atras
        seguidas = seguidas + 1 if atras else 0
        largas += seguidas == REVERSA_LARGA + 1
        _, _, done, ok = env.step(a)
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif)
        if (env.idx - ref_idx) * C.DS >= ATASCO_M:
            ref_idx, ref_t = env.idx, env.t
        elif env.t - ref_t >= ATASCO_PASOS:
            atascos += 1; ref_idx, ref_t = env.idx, env.t
    rama = [t == l_ for l_, t in zip(env.bif_lado, env.bif_tomada) if t != 0]
    res = (ok, env.idx / len(env.tr), env.t, rev / max(1, env.t), sum(rama), len(env.bif_lado), largas, atascos)
    return (res, env) if devolver_env else res


def puntaje(res):
    s = 0.0
    for ok, avance, pasos, frev, _, _, largas, atascos in res:
        s += ((1 + 0.5 * max(0.0, 1 - pasos / 1500) - CASTIGO_REVERSA * frev) if ok else 0.5 * avance)             - CASTIGO_LARGA * min(largas, 5) - CASTIGO_ATASCO * min(atascos, 5)
    return s / len(res)


def evaluar(args):
    params, semillas = args
    res = [correr(params, s) for s in semillas]
    n = len(res); okn = sum(r[0] for r in res)
    return dict(params=params, puntaje=round(puntaje(res), 4), completadas=round(okn / n, 3),
                avance=round(sum(r[1] for r in res) / n, 3),
                pasos=round(sum(r[2] for r in res if r[0]) / max(1, okn)),
                reversa=round(sum(r[3] for r in res) / n, 3),
                rama=round(sum(r[4] for r in res) / max(1, sum(r[5] for r in res)), 3),
                largas=round(sum(r[6] for r in res) / n, 2), atascos=round(sum(r[7] for r in res) / n, 2))


def _preparar():
    C.OFF_MAX = OFF_MAX_REAL


# ---------------------------------------------------------------- candidatos
def actuales():
    import conductor_predictivo as CP
    c = CP.crear("predictivo", busqueda=C.BUSQUEDA_PI)
    return {k: getattr(c, k) for k in ESPACIO}


def semilla_extra():
    """Punto de partida opcional: json con parámetros en la variable de entorno SEMILLA_PISTA_REAL."""
    ruta = os.environ.get("SEMILLA_PISTA_REAL")
    return json.load(open(ruta, encoding="utf-8")) if ruta else None


def sortear(rng):
    return {k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)) for k, (t, a, b) in ESPACIO.items()}


def vecino(base, rng, fuerza):
    c = dict(base)
    for k, (t, a, b) in ESPACIO.items():
        if rng.random() < 0.35:
            if t == "real":
                c[k] = round(min(b, max(a, c[k] + rng.gauss(0, fuerza * (b - a)))), 3)
            else:
                paso = max(1, round(fuerza * (b - a)))
                c[k] = min(b, max(a, c[k] + rng.randint(-paso, paso)))
    return c


def a_mano(base):
    """Variantes pensadas a mano para comparar."""
    v = {}
    # "regresar al último negro y avanzar": reversa solo hasta volver a ver la cinta, sin pasos extra
    v["ultimo negro"] = dict(base, extra_reversa=0, prep=0, min_reversa=0, atras_recto=0, rev_fuerte=0)
    v["ultimo negro + busca 4"] = dict(v["ultimo negro"], busqueda=4)
    v["busca 6"] = dict(base, busqueda=6)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    ap.add_argument("--comparar", action="store_true")
    ap.add_argument("--grande", action="store_true", help="~4 veces más simulaciones (~1 hora con 8 núcleos)")
    ap.add_argument("--procesos", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--carpeta", default="pruebas_pista_real")
    a = ap.parse_args()
    if a.rapido:
        N1, P1, K2, N2, P2, K3, P3 = 60, 12, 5, 4, 30, 4, 60
    elif a.grande:
        N1, P1, K2, N2, P2, K3, P3 = 2400, 30, 30, 10, 100, 12, 500
    else:
        N1, P1, K2, N2, P2, K3, P3 = 1200, 24, 24, 8, 80, 10, 400
    carpeta = os.path.join(AQUI, a.carpeta); os.makedirs(carpeta, exist_ok=True)
    rng = random.Random(2030)
    base = actuales()
    A = list(range(1000, 1000 + P1)); B = list(range(5000, 5000 + P2)); V = list(range(90000, 90000 + P3))
    t0 = time.time()
    with Pool(a.procesos, initializer=_preparar) as pool:
        manos = a_mano(base)
        if a.comparar:
            cands = {"ACTUAL": base, **manos}
            res = pool.map(evaluar, [(c, V) for c in cands.values()])
            for n, r in zip(cands, res):
                print(f"{n:<26} puntaje {r['puntaje']:.3f}  completa {r['completadas']:.0%}  pasos {r['pasos']}  "
                      f"reversa {r['reversa']:.0%}  rama {r['rama']:.0%}")
            return
        extra = semilla_extra()
        if extra:
            manos["semilla"] = extra
        centro = extra or base
        cands = [base, *manos.values()] + [vecino(centro, rng, 0.15) for _ in range(N1 // 2)] \
            + [sortear(rng) for _ in range(N1 - N1 // 2)]
        print(f"Fase 1: {len(cands)} candidatos x {P1} pistas", flush=True)
        r1 = []
        for i, r in enumerate(pool.imap_unordered(evaluar, [(c, A) for c in cands], chunksize=4), 1):
            r1.append(r)
            if i % 100 == 0:
                m = max(r1, key=lambda x: x["puntaje"])
                print(f"  {i}/{len(cands)} mejor {m['puntaje']} completa {m['completadas']} ({time.time() - t0:.0f} s)",
                      flush=True)
        r1.sort(key=lambda x: -x["puntaje"])
        semillas = [x["params"] for x in r1[:K2]]
        cands2 = semillas + [vecino(s, rng, 0.10) for s in semillas for _ in range(N2)]
        print(f"Fase 2: {len(cands2)} candidatos x {P2} pistas ({time.time() - t0:.0f} s)", flush=True)
        r2 = sorted(pool.map(evaluar, [(c, B) for c in cands2], chunksize=2), key=lambda x: -x["puntaje"])
        semillas = [x["params"] for x in r2[:8 if a.grande else 6]]
        cands2b = semillas + [vecino(s, rng, 0.05) for s in semillas for _ in range(12 if a.grande else 8)]
        print(f"Fase 2b: {len(cands2b)} candidatos x {P2} pistas ({time.time() - t0:.0f} s)", flush=True)
        B2 = list(range(7000, 7000 + P2))
        r2b = sorted(pool.map(evaluar, [(c, B2) for c in cands2b], chunksize=2), key=lambda x: -x["puntaje"])
        fin = []
        for x in r2[:K3] + r2b[:K3]:
            if x["params"] not in fin:
                fin.append(x["params"])
        nombres = ["finalista"] * len(fin) + ["ACTUAL"] + list(manos)
        fin += [base, *manos.values()]
        print(f"Fase 3: {len(fin)} finalistas x {P3} pistas nuevas ({time.time() - t0:.0f} s)", flush=True)
        r3 = pool.map(evaluar, [(c, V) for c in fin])
    for n, r in zip(nombres, r3):
        r["nombre"] = n
    r3.sort(key=lambda x: -x["puntaje"])
    json.dump(dict(fase3=r3, fisica=FISICA, segundos=round(time.time() - t0)),
              open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)
    lin = ["# Conductor en la pista real (simulada)", "",
           f"Validación en {P3} pistas nuevas. Tiempo: {time.time() - t0:.0f} s.", "",
           "| Conductor | Puntaje | Completa | Pasos | Reversa | Reversas largas/vuelta | Atascos/vuelta | Rama |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in r3:
        lin.append(f"| {r['nombre']} | {r['puntaje']} | {r['completadas']:.0%} | {r['pasos']} | {r['reversa']:.0%} | "
                   f"{r.get('largas', '-')} | {r.get('atascos', '-')} | {r['rama']:.0%} |")
    lin += ["", "Mejor:", "", "```", json.dumps(r3[0]["params"], indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    print("\n".join(lin))


if __name__ == "__main__":
    main()
