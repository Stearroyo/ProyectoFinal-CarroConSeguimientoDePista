"""Verifica el VERDE en la GPU (sim_gpu.py, acción pi_conducir.RetrocesoVerde) contra sim_realista en el procesador.

    py sim_gpu_verde.py                 # ~1-2 min: debe terminar con "VERIFICACIÓN VERDE OK"

El verde empieza en un paso sorteado por semilla (como validar_candidato.py: random.Random(semilla).randint(100, 700)).
La acción nueva (retroceso_camino.RetrocesoCamino) todavía NO está en la GPU.
"""
import os, random, sys, time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import entrenar_todo as E  # noqa: E402
import sim_gpu  # noqa: E402
import sim_realista as S  # noqa: E402

CAMPOS_V = ["verde_activa", "verde_atras", "verde_salio", "verde_fin_perdida", "verde_t0", "verde_pasos",
            "verde_seguidas_max", "verde_adelante", "verde_tramos"]


def paso_verde(s):
    return random.Random(s).randint(100, 700)


def _cpu(args):
    params, s, rangos, cfg = args
    import pi_conducir as P
    sim_gpu._poner_config(cfg)
    S.BIF_PARAMS = {}
    p, eg, bif = sim_gpu.separar(params)
    S.BIF_PARAMS = bif
    r = S.correr(p, s, rangos=rangos, espera_giro=eg, verde=(paso_verde(s), P.RetrocesoVerde))
    S.BIF_PARAMS = {}
    return r


def main(n_cands=8, n_sem=150):
    rng = random.Random(77)
    actual = dict(S.conductor_actual(), espera_giro=2)
    cands = [actual] + [E.vecino(actual, rng, 0.15) for _ in range(n_cands - 1)]
    ok_total = True
    with Pool(os.cpu_count()) as pool:
        for nombre_cfg, extra in (("V medida", {}), ("V medida + llegada torcida", dict(GIRO_AVISO=(-10, 25),
                                                                                     CORRIDO_AVISO=(-0.03, 0.03)))):
            cfg = dict(E.SIM, **extra)
            sim_gpu._poner_config(cfg); sim_gpu._cache.clear()
            for nom, rangos in (("normal", S.REAL), ("duro", E.DURO)):
                sems = list(range(888000, 888000 + n_sem))
                t0 = time.time()
                salida, datos = sim_gpu.correr_crudo(cands, sems, rangos, pool, verde=[paso_verde(s) for s in sems])
                tg = time.time() - t0; t0 = time.time()
                cpu = pool.map(_cpu, [(c, s, rangos, cfg) for c in cands for s in sems], chunksize=2)
                tc = time.time() - t0
                iguales = total = 0; difs = {}
                for i in range(len(cands)):
                    for a, b in zip(sim_gpu.a_dicts(salida[i], datos), cpu[i * n_sem:(i + 1) * n_sem]):
                        total += 1
                        malos = [k for k in sim_gpu.CAMPOS + CAMPOS_V
                                 if (a.get(k) != b.get(k) if k in ("bif", "llegada", "verde_fin_perdida")
                                     else abs(a.get(k, 0) - b.get(k, 0)) > 1e-12)]
                        for k in ("verde_off_max", "verde_fin_off"):
                            if round(a.get(k, 0) * 1e6) != round(b.get(k, 0) * 1e6):
                                malos.append(k)
                        iguales += not malos
                        for k in malos:
                            difs[k] = difs.get(k, 0) + 1
                print(f"{nombre_cfg:28s} {nom:6s}: vueltas IDÉNTICAS con verde {iguales}/{total} ({iguales / total:.1%})  "
                      f"(GPU {tg:.1f} s, CPU {tc:.1f} s)" + (f"  distintos: {difs}" if difs else ""), flush=True)
                ok_total &= iguales == total
    print("\nVERIFICACIÓN VERDE", "OK" if ok_total else "FALLÓ")
    return ok_total


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
