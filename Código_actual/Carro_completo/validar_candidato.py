"""Valida un candidato (JSON con sus parámetros) contra el ACTUAL. Uso: py validar_candidato.py archivo.json
Siempre en el procesador (sim_realista.py, la referencia) en el simulador de la laptop, con la V REAL (aviso 3-9 cm después de la
división, para al ver el amarillo) y con/sin un verde (RetrocesoVerde) en un momento al azar."""
import json, os, sys, random
from multiprocessing import Pool
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import sim_realista as S, pi_conducir as P

A = json.load(open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(AQUI, "resultados_desktop", "A_equilibrada_mejor.json")))
if "params" in A: A = A["params"]
# (desktop 01/12) los bif_* del candidato (maniobra de la V) se aplican con S.BIF_PARAMS; antes se descartaban
BIF = {k[4:]: v for k, v in A.items() if k.startswith("bif_")}
A = {k: v for k, v in A.items() if not k.startswith("bif_")}
ACT = dict(S.conductor_actual(), espera_giro=2)
CASOS = {"ACTUAL": ACT, "CANDIDATO (como se entrenó)": A, "CANDIDATO con inercia 0 (como en la Pi)": dict(A, inercia=0)}


def uno(a):
    nom, s, verde, duro = a
    # (01/12 ~15:00, desktop) V MEDIDA: el aviso llega con los sensores 3-9 cm DESPUÉS de la división (antes 0,26 antes)
    S.FRENO = 0.6; S.ANTICIPO = (-0.09, -0.03); S.ANTICIPO_V = None; S.PARAR_AVISO = True
    S.BIF_PARAMS = BIF if nom.startswith("CANDIDATO") else {}
    p = dict(CASOS[nom]); eg = int(p.pop("espera_giro", 2))
    v = (random.Random(s).randint(100, 700), P.RetrocesoVerde) if verde else None
    rangos = S.REAL
    if duro:
        rangos = dict(S.REAL, vibra=(0.45, 0.70), golpe=(0.3, 0.9), golpe_grande=(0.01, 0.05), patina=(0.70, 0.95),
                      brillo_min=(0.45, 0.9), pega=(0.1, 0.35), calib=(0.65, 1.15), friccion=(0.05, 0.15))
    return S.correr(p, s, rangos=rangos, espera_giro=eg, verde=v)


if __name__ == "__main__":
    print("V del candidato (bif_):", BIF or "la de bifurcacion_decidida.PARAMETROS", flush=True)
    with Pool(os.cpu_count()) as pool:
        for etiqueta, verde, duro, n in (("normal", False, False, 3000), ("con verde", True, False, 2000), ("duro", False, True, 1500)):
            for nom in CASOS:
                R = pool.map(uno, [(nom, s, verde, duro) for s in range(260000, 260000 + n)], chunksize=10)
                m = S.resumen(R)
                izq = [t for r in R for p_, t in r["bif"] if p_ == 1]
                der = [t for r in R for p_, t in r["bif"] if p_ == -1]
                print(f"{etiqueta:9} {nom:31} completa {m['completa']:.1%} pasos {m['pasos']:.0f} rev {m['reversa']:.0%} "
                      f"16+ {m['rev_tope']:.1%} cm/v {m['rev_cm_vuelta']:.0f} atascos {m['atascos']:.2f} "
                      f"cruces {m['cruces_100']:.1f} izq {sum(t == 1 for t in izq) / max(1, len(izq)):.0%} "
                      f"der {sum(t == -1 for t in der) / max(1, len(der)):.0%}", flush=True)
