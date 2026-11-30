"""Animación de 30 pistas a la vez: cómo hace la maniobra de la bifurcación (la marca AMARILLA).

    py ver_bifurcaciones.py                       # la maniobra decidida (valores actuales) -> GIF
    py ver_bifurcaciones.py --maniobra borde      # la vieja (seguir el borde), para comparar
    py ver_bifurcaciones.py --n 30 --semilla 5

Cada recuadro es una pista distinta del simulador (física sorteada, como en el entrenamiento): el carro llega
a la V, frena donde el sensor de color vería la marca amarilla (sensores de la cinta entre 2 cm antes y 20 cm
después del inicio de la V), se le pide una rama al azar y hace la maniobra. El rastro es azul hacia adelante
y rojo en reversa; los dos puntos negros son los sensores de la cinta. Al final: verde = tomó la rama pedida,
rojo = la otra. Se guarda en pruebas_bifurcacion/bifurcaciones.gif.
"""
import argparse
import math
import os
import random
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import config_carro as C  # noqa: E402
import entrenar_bifurcacion as E  # noqa: E402
import optimizar_conductor as O  # noqa: E402


def simular(nombre, tipo, semilla, antes=40, despues=170):
    """Corre la pista y guarda la historia alrededor de la primera bifurcación."""
    import simulador
    import conductor_predictivo as CP
    from comun import ACTIONS, ConductorConBifurcacion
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
        return None
    rng2 = random.Random(semilla * 31 + 7)
    env.bif_aviso_idx = [i0 + int(rng2.uniform(*E.AVISO_M) / C.DS) for i0, _, _ in env.tr.bifs]
    base = CP.crear("predictivo")
    if nombre == "borde":
        pol = ConductorConBifurcacion(base, int(C.BIF_SEG / C.DT))
    else:
        from bifurcacion_decidida import ConductorBifurcacionDecidida
        pol = ConductorBifurcacionDecidida(base)
    pol.reiniciar()
    hist = []; t_aviso = None; lado = None; done = False; paso = 0
    while not done:
        a = pol(env.perc)
        _, _, done, ok = env.step(a)
        c, s = math.cos(env.th), math.sin(env.th)
        sens = [(env.x + C.SX * c - sy * s, env.y + C.SX * s + sy * c) for sy in (C.SY, -C.SY)]
        hist.append((env.x, env.y, env.th, ACTIONS[a][0], sens, getattr(pol, "activo", False)))
        if env.aviso_bif is not None and t_aviso is None:
            env.v_real = 0.0; lado = env.aviso_bif; t_aviso = paso
            pol.avisar(env.aviso_bif)
        elif env.aviso_bif is not None:
            env.v_real = 0.0; pol.avisar(env.aviso_bif)
        paso += 1
        if t_aviso is not None and paso > t_aviso + despues:
            break
    if t_aviso is None:
        return None
    i0, im, i1 = env.tr.bifs[0]
    tomada = env.bif_tomada[0]
    return dict(pts=env.tr.pts, alt=env.tr.alt, i0=i0, i1=i1, hist=hist[max(0, t_aviso - antes):],
                t0=min(antes, t_aviso), lado=lado, tomada=tomada)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maniobra", choices=["decidida", "borde"], default="decidida")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--semilla", type=int, default=2026)
    ap.add_argument("--salida", default=os.path.join(AQUI, "pruebas_bifurcacion", "bifurcaciones.gif"))
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter

    corridas = []; rng = random.Random(a.semilla)
    while len(corridas) < a.n:
        r = simular(a.maniobra, rng.choice(["foto", "foto", "mixta"]), rng.randrange(10 ** 9))
        if r:
            corridas.append(r)
    bien = sum(1 for r in corridas if r["tomada"] == r["lado"])
    cols = 6; filas = math.ceil(a.n / cols)
    fig, ejes = plt.subplots(filas, cols, figsize=(cols * 2.6, filas * 2.6))
    ejes = ejes.ravel()
    titulo = "decidida" if a.maniobra == "decidida" else "seguir el borde (la vieja)"
    fig.suptitle(f"Maniobra '{titulo}' en {a.n} bifurcaciones a la vez: tomó la rama pedida en {bien} de {a.n} "
                 f"({100 * bien / a.n:.0f} %)", fontsize=13)
    artistas = []
    for ax, r in zip(ejes, corridas):
        i0, i1 = r["i0"], r["i1"]
        lo, hi = max(0, i0 - 120), min(len(r["pts"]), i1 + 80)
        for w in (r["pts"], r["alt"]):
            ax.plot(w[lo:hi, 0], w[lo:hi, 1], color="#222", lw=3.2, solid_capstyle="round")
        cx, cy = r["pts"][i0 + (i1 - i0) // 3]
        ax.set_xlim(cx - 0.55, cx + 0.55); ax.set_ylim(cy - 0.55, cy + 0.55)
        ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(f"piden {'IZQUIERDA' if r['lado'] > 0 else 'DERECHA'}", fontsize=9)
        adel, = ax.plot([], [], ".", color="#1f6fd1", ms=2)
        atras, = ax.plot([], [], ".", color="#d1301f", ms=2)
        carro, = ax.plot([], [], "-", color="#e0a000", lw=2.5)
        sens, = ax.plot([], [], "o", color="black", ms=3)
        marca, = ax.plot([], [], "s", color="#f5c400", ms=7, mec="black")
        artistas.append((ax, r, adel, atras, carro, sens, marca))
    for ax in ejes[len(corridas):]:
        ax.axis("off")
    n_frames = max(len(r["hist"]) for r in corridas)
    paso_frame = 2

    def dibujar(k):
        k = min(k * paso_frame, n_frames - 1)
        cambiados = []
        for ax, r, adel, atras, carro, sens, marca in artistas:
            h = r["hist"][:min(k + 1, len(r["hist"]))]
            if not h:
                continue
            xa = [p[0] for p in h if p[3] > 0]; ya = [p[1] for p in h if p[3] > 0]
            xr = [p[0] for p in h if p[3] < 0]; yr = [p[1] for p in h if p[3] < 0]
            adel.set_data(xa, ya); atras.set_data(xr, yr)
            x, y, th, _, ss, activo = h[-1]
            c, s = math.cos(th), math.sin(th)
            carro.set_data([x, x + C.SX * c], [y, y + C.SX * s])
            sens.set_data([p[0] for p in ss], [p[1] for p in ss])
            if len(h) > r["t0"]:
                xm, ym = r["hist"][r["t0"]][0], r["hist"][r["t0"]][1]
                marca.set_data([xm], [ym])
            if len(h) >= len(r["hist"]):
                ok = r["tomada"] == r["lado"]
                ax.set_title(("✓ " if ok else "✗ ") + ("IZQUIERDA" if r["lado"] > 0 else "DERECHA"),
                             fontsize=10, color="#1a8a1a" if ok else "#c0201a", fontweight="bold")
            cambiados += [adel, atras, carro, sens, marca]
        return cambiados

    anim = FuncAnimation(fig, dibujar, frames=n_frames // paso_frame + 8, interval=80, blit=False)
    os.makedirs(os.path.dirname(a.salida), exist_ok=True)
    anim.save(a.salida, writer=PillowWriter(fps=12), dpi=55)
    print(f"Listo: {a.salida}  ({bien} de {a.n} bien)")


if __name__ == "__main__":
    main()
