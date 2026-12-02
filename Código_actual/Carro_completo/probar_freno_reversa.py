"""Bloqueo de reversa al tocar el amarillo (pedido de la usuaria, corrida #23) sobre la V activa: rejilla en la GPU.

    py probar_freno_reversa.py      # ~2-3 min

Prueba combinaciones de deriv_reset (conductor: no usar el error de antes de la maniobra), rev_presupuesto (pasos de reversa
máximos desde el amarillo), post_avance (pasos tras la maniobra en que sigue el límite), post_bloqueo (pasos sin girar hacia la
otra rama) y post_forzar (en esos pasos, ir recto = girar hacia la rama pedida). Llegada a la V torcida (-10..25°) y corrida
(±5 cm), aviso 3-9 cm después de la división, para. Puntaje: la peor rama, castigando si completa menos que la V activa.
Resultado en pruebas_freno_reversa/.
"""
import itertools, json, os, sys, time
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import entrenar_todo as E  # noqa: E402
import sim_gpu  # noqa: E402
import sim_realista as S  # noqa: E402

LLEGADA = dict(GIRO_AVISO=(-10, 25), CORRIDO_AVISO=(-0.05, 0.05))


def main():
    base = dict(S.conductor_actual(), espera_giro=2)
    combos = []
    for dr, rp, pa, pb, pf in itertools.product((0, 1), (0, 10, 15, 20), (0, 10, 20), (0, 6, 12), (0, 1)):
        if pf and not pb:
            continue
        combos.append(dict(deriv_reset=dr, bif_rev_presupuesto=rp, bif_post_avance=pa if rp else 0,
                           bif_post_bloqueo=pb, bif_post_forzar=pf))
    combos = [dict(c) for c in {json.dumps(c, sort_keys=True): c for c in combos}.values()]
    cands = [dict(base, **c) for c in combos]
    t0 = time.time()
    E.poner_sim(dict(E.SIM, **LLEGADA)); sim_gpu._cache.clear()

    def medir(cs, sems, rangos):
        r = sim_gpu.evaluar(cs, sems, rangos, resumir=E.resumir)
        return [dict(completa=x["completa"], izq=x["rama_izq"], der=x["rama_der"], atascos=x["atascos"],
                     atascos_fuera=x["atascos_fuera"], rev_dentro=x["rev_dentro"], rev16_fuera=x["rev16_fuera"]) for x in r]

    def puntaje(m, b):
        return min(m["izq"], m["der"]) - 3 * max(0.0, b["completa"] - 0.003 - m["completa"])

    r1 = medir([base] + cands, list(range(41_000_000, 41_006_000)), S.REAL)
    b1 = r1[0]
    orden = sorted(range(len(cands)), key=lambda i: -puntaje(r1[i + 1], b1))[:10]
    fin = [cands[i] for i in orden]
    sems2 = list(range(42_000_000, 42_020_000))
    r2 = medir([base] + fin, sems2, S.REAL); r2d = medir([base] + fin, sems2[:10000], E.DURO)
    E.poner_sim(); sim_gpu._cache.clear()               # y sin torcer (llegada "normal")
    r2s = medir([base] + fin, sems2[:10000], S.REAL)
    filas = []
    for j, c in enumerate([None] + fin):
        cfg = "V activa (K)" if c is None else json.dumps({k: v for k, v in c.items() if k in combos[0]})
        filas.append((cfg, r2[j], r2d[j], r2s[j], puntaje(r2[j], r2[0]) + 0.5 * puntaje(r2d[j], r2d[0])))
    filas = [filas[0]] + sorted(filas[1:], key=lambda f: -f[4])
    carpeta = os.path.join(AQUI, "pruebas_freno_reversa"); os.makedirs(carpeta, exist_ok=True)
    lin = ["# Bloqueo de reversa al tocar el amarillo (V activa + rejilla)", "",
           f"{len(cands)} combinaciones x 6000 vueltas; las 10 mejores en 20.000 nuevas (torcido -10..25°, ±5 cm), 10.000 en el "
           f"duro y 10.000 sin torcer. {time.time() - t0:.0f} s.", "",
           "| Configuración | Torcido: completa / izq / der | Duro: completa / izq / der | Sin torcer: izq / der | Atrás dentro de la V | Atascos fuera |",
           "| --- | --- | --- | --- | --- | --- |"]
    for cfg, m, d, sn, _ in filas:
        lin.append(f"| `{cfg}` | {m['completa']:.1%} / {m['izq']:.1%} / {m['der']:.1%} | {d['completa']:.1%} / {d['izq']:.1%} / "
                   f"{d['der']:.1%} | {sn['izq']:.1%} / {sn['der']:.1%} | {m['rev_dentro']:.1f} | {m['atascos_fuera']:.2f} |")
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    json.dump([dict(cfg=f[0], torcido=f[1], duro=f[2], sin_torcer=f[3]) for f in filas],
              open(os.path.join(carpeta, "resultados.json"), "w"), indent=1)
    print("\n".join(lin))


if __name__ == "__main__":
    main()
