"""Búsqueda SOLO de la maniobra de la V (bifurcacion_decidida.PARAMETROS) con el conductor fijo (VARIANTES["predictivo"]).

    py optimizar_v.py            # ~12-15 min con 8 hilos (laptop)
    py optimizar_v.py --rapido

Geometría real: el aviso llega con los sensores de cinta entre 20 y 32 cm antes de la V (sorteado por vuelta) y el
carro se detiene al ver el amarillo (la Pi pregunta la rama). Puntaje: la rama PEOR de las dos (izquierda o derecha),
castigando si completa menos que el actual o si la izquierda baja de 98 %. Resultado en pruebas_v/.
"""
import argparse, json, os, random, sys, time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import sim_realista as S  # noqa: E402
import bifurcacion_decidida as BD  # noqa: E402

# (01/12 ~14:40) V MEDIDA: al contar el amarillo los sensores de cinta ya están 3-9 cm DESPUÉS de la división, así que
# se busca la maniobra v2 (acercar_cm = 0: los sensores ya están en la V). Con la v3 (acercar 31) la derecha daba 3 %.
ESPACIO = dict(buscar_atras=("ent", 10, 45), reversa=("ent", 0, 16), giro_reversa=("ent", 0, 1), avance_min=("ent", 0, 6),
               avance=("ent", 4, 22), cortar=("ent", 0, 1), ventana=("ent", 25, 70), busca=("ent", 0, 5),
               busca_atras=("ent", 4, 20), umbral=("real", 0.28, 0.45), atras_extra=("ent", 0, 8),
               atras_extra_der=("ent", 0, 14))
FIJOS = dict(comprometido=1, volver=0, acercar_cm=0)
ANTICIPO = (-0.09, -0.03)


def uno(a):
    bif, s = a
    S.FRENO = 0.6; S.ANTICIPO = ANTICIPO; S.ANTICIPO_V = None; S.PARAR_AVISO = True; S.BIF_PARAMS = bif
    p = S.conductor_actual(); p.pop("espera_giro", None)
    return S.correr(p, s, espera_giro=2)


def medir(R):
    izq = [t for r in R for p, t in r["bif"] if p == 1]; der = [t for r in R for p, t in r["bif"] if p == -1]
    return dict(completa=sum(r["ok"] for r in R) / len(R), izq=sum(t == 1 for t in izq) / max(1, len(izq)),
                der=sum(t == -1 for t in der) / max(1, len(der)), n_izq=len(izq), n_der=len(der))


def puntaje(m, base):
    return (min(m["izq"], m["der"]) - 3 * max(0.0, base["completa"] - 0.005 - m["completa"])
            - 3 * max(0.0, 0.98 - m["izq"]))


def evaluar(pool, cands, semillas):
    trabajos = [(c, s) for c in cands for s in semillas]
    R = pool.map(uno, trabajos, chunksize=8)
    n = len(semillas)
    return [medir(R[i * n:(i + 1) * n]) for i in range(len(cands))]


def sortear(rng):
    return {k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)) for k, (t, a, b) in ESPACIO.items()}


def vecino(c, rng, f=0.2):
    c = dict(c)
    for k, (t, a, b) in ESPACIO.items():
        if rng.random() < 0.4:
            c[k] = (round(min(b, max(a, c[k] + rng.gauss(0, f * (b - a)))), 3) if t == "real"
                    else min(b, max(a, c[k] + rng.randint(-max(1, round(f * (b - a))), max(1, round(f * (b - a)))))))
    return c


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--rapido", action="store_true"); a = ap.parse_args()
    N1, P1, K, P2 = (12, 40, 3, 80) if a.rapido else (160, 200, 10, 1000)
    rng = random.Random(1301)
    actual = dict(buscar_atras=33, reversa=11, giro_reversa=1, avance_min=1, avance=15, cortar=0, ventana=42, busca=3,
                  busca_atras=13, umbral=0.36, atras_extra=0, atras_extra_der=0)   # la v2 original
    cands = [actual] + [vecino(actual, rng) for _ in range(N1 // 2)] + [sortear(rng) for _ in range(N1 - 1 - N1 // 2)]
    carpeta = os.path.join(AQUI, "pruebas_v"); os.makedirs(carpeta, exist_ok=True)
    t0 = time.time()
    with Pool(os.cpu_count()) as pool:
        A = list(range(300000, 300000 + P1))
        r1 = evaluar(pool, [dict(c, **FIJOS) for c in cands], A)
        base = r1[0]
        orden = sorted(range(len(cands)), key=lambda i: -puntaje(r1[i], base))
        print(f"Fase 1 ({time.time() - t0:.0f} s). Actual: completa {base['completa']:.1%} izq {base['izq']:.0%} der {base['der']:.0%}", flush=True)
        for i in orden[:K]:
            print(f"  {i:3d} completa {r1[i]['completa']:.1%} izq {r1[i]['izq']:.0%} der {r1[i]['der']:.0%} {cands[i]}", flush=True)
        fin = [0] + [i for i in orden[:K] if i != 0]
        B = list(range(310000, 310000 + P2))
        r2 = evaluar(pool, [dict(cands[i], **FIJOS) for i in fin], B)
    base2 = r2[0]
    res = sorted(zip(fin, r2), key=lambda x: -puntaje(x[1], base2))
    lin = ["# Maniobra de la V (solo la V, conductor fijo)", "",
           f"Aviso 3-9 cm DESPUÉS de la división (V medida), para al ver el amarillo; maniobra v2. Validación {P2} vueltas nuevas. {time.time() - t0:.0f} s.", "",
           "| Candidato | Completa | Izquierda | Derecha | Parámetros |", "| --- | --- | --- | --- | --- |"]
    for i, m in res:
        lin.append(f"| {'ACTUAL' if i == 0 else i} | {m['completa']:.1%} | {m['izq']:.1%} | {m['der']:.1%} | `{json.dumps(cands[i])}` |")
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    json.dump(dict(fase2=[dict(m, id=i, params=cands[i]) for i, m in res]), open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)
    print("\n".join(lin), flush=True)


if __name__ == "__main__":
    main()
