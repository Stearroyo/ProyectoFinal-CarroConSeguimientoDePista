"""Dibujos del entrenamiento y animaciones del carro (necesita matplotlib).

- MonitorEntrenamiento: ventana en vivo mientras entrena (último recorrido + curva de aprendizaje),
  y al final guarda la curva en un PNG.
- animar(): el carro manejando una pista, con la carrocería, las ruedas, los sensores y la
  acción que eligió en cada momento. En ventana o guardado como GIF.
"""
import math
from collections import deque

import numpy as np

import config_carro as C
from comun import NOMBRES


def _pyplot(interactivo):
    import matplotlib
    if not interactivo:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def dibujar_pista(ax, pista):
    ax.plot(pista.pts[:, 0], pista.pts[:, 1], color="0.15", lw=3, alpha=0.35, solid_capstyle="round")
    for i0, _, i1 in pista.bifs:
        ax.plot(pista.alt[i0:i1 + 1, 0], pista.alt[i0:i1 + 1, 1], color="0.15", lw=3, alpha=0.35)
    ax.set_aspect("equal")


# ======================================================================
#  Entrenamiento en vivo
# ======================================================================
class MonitorEntrenamiento:
    """Se pasa como `al_episodio` a simulador.train().
    vivo=True abre una ventana que se actualiza cada `cada` pistas."""

    def __init__(self, episodios, vivo=False, cada=25, ventana=200):
        self.episodios = episodios; self.vivo = vivo; self.cada = cada
        self.ok = deque(maxlen=ventana); self.ret = deque(maxlen=ventana)
        self.curva = []      # (episodio, % completadas, recompensa media, exploración)
        self.plt = _pyplot(vivo)
        if vivo:
            self.plt.ion()
            self.fig, (self.ax_pista, self.ax_curva) = self.plt.subplots(1, 2, figsize=(13, 6))
            self.fig.canvas.manager.set_window_title("Entrenamiento del carrito")
            self.plt.show(block=False)

    def __call__(self, ep, env, ok, total, eps, Q):
        self.ok.append(ok); self.ret.append(total)
        if (ep + 1) % 10 == 0 or ep + 1 == self.episodios:
            self.curva.append((ep + 1, 100 * sum(self.ok) / len(self.ok), float(np.mean(self.ret)), eps))
        if self.vivo and ((ep + 1) % self.cada == 0 or ep + 1 == self.episodios):
            self._dibujar(ep, env, ok, eps)

    def _dibujar_curva(self, ax):
        ax.clear()
        if not self.curva:
            return
        c = np.array(self.curva)
        ax.plot(c[:, 0], c[:, 1], color="tab:green", lw=2, label="% pistas completadas (últimas 200)")
        ax.plot(c[:, 0], 100 * c[:, 3], color="tab:gray", lw=1, ls="--", label="% exploración (acciones al azar)")
        ax.set_ylim(-2, 102); ax.set_xlim(0, self.episodios)
        ax.set_xlabel("pistas entrenadas"); ax.set_ylabel("%"); ax.grid(alpha=0.3)
        ax2 = ax.twinx(); ax2.plot(c[:, 0], c[:, 2], color="tab:purple", lw=1, alpha=0.6)
        ax2.set_ylabel("recompensa media", color="tab:purple")
        ax.legend(loc="upper left", fontsize=8)

    def _dibujar(self, ep, env, ok, eps):
        ax = self.ax_pista; ax.clear()
        dibujar_pista(ax, env.tr)
        cam = np.array(env.camino)
        for d, color in ((1, "tab:blue"), (-1, "tab:red")):
            m = cam[:, 2] == d
            ax.scatter(cam[m, 0], cam[m, 1], s=2, color=color)
        ax.set_title(f"Pista {ep + 1}: {'COMPLETÓ' if ok else 'se salió'} en {env.t} pasos "
                     f"(azul adelante, rojo reversa)", fontsize=10)
        self._dibujar_curva(self.ax_curva)
        self.ax_curva.set_title(f"Exploración {eps:.0%}", fontsize=10)
        self.fig.canvas.draw_idle(); self.plt.pause(0.001)

    def guardar(self, ruta):
        fig, ax = self.plt.subplots(figsize=(8, 4.5))
        self._dibujar_curva(ax)
        ax.set_title("Curva de aprendizaje")
        fig.savefig(ruta, dpi=110, bbox_inches="tight"); self.plt.close(fig)


# ======================================================================
#  Animación de un recorrido
# ======================================================================
def _forma_carro(x, y, th, delta, L):
    """Polígonos de la carrocería y de las ruedas delanteras."""
    c, s = math.cos(th), math.sin(th)
    def g(px, py):                       # del sistema del carro al mundo
        return (x + px * c - py * s, y + px * s + py * c)
    ancho = 0.12
    cuerpo = [g(-0.04, -ancho / 2), g(C.SX, -ancho / 2), g(C.SX, ancho / 2), g(-0.04, ancho / 2)]
    ruedas = []
    for lado in (-1, 1):
        cx, cy = L, lado * ancho / 2
        cd, sd = math.cos(delta), math.sin(delta)
        pts = [(-0.025, -0.008), (0.025, -0.008), (0.025, 0.008), (-0.025, 0.008)]
        ruedas.append([g(cx + px * cd - py * sd, cy + px * sd + py * cd) for px, py in pts])
    for lado in (-1, 1):                 # traseras
        cx, cy = 0.0, lado * ancho / 2
        ruedas.append([g(cx + px, cy + py) for px, py in ((-0.025, -0.008), (0.025, -0.008), (0.025, 0.008), (-0.025, 0.008))])
    sensores = [g(C.SX, C.SY), g(C.SX, -C.SY)]
    return cuerpo, ruedas, sensores


def grabar_recorrido(env, pol):
    """Corre una pista y guarda todo lo necesario para animarla."""
    cuadros = []; done = False; ok = False
    while not done:
        a = pol(env.perc)
        _, _, done, ok = env.step(a)
        if env.aviso_bif is not None and hasattr(pol, "avisar"):
            pol.avisar(env.aviso_bif)
        cuadros.append(dict(x=env.x, y=env.y, th=env.th, delta=env.delta, a=a, l=env.perc.l,
                            r=env.perc.r, perdida=env.perc.is_lost, t=env.t,
                            bif=(pol.lado if getattr(pol, "activo", False) else 0)))
    return cuadros, ok


def animar(env, pol, titulo="", gif=None, cada=1, fps=20, zoom=False):
    """Muestra (o guarda en GIF) el carro manejando la pista de `env` (ya con reset())."""
    plt = _pyplot(gif is None)
    from matplotlib.animation import FuncAnimation, PillowWriter
    from matplotlib.patches import Polygon

    cuadros, ok = grabar_recorrido(env, pol)
    cuadros = cuadros[::cada]
    fig, ax = plt.subplots(figsize=(8, 8))
    dibujar_pista(ax, env.tr)
    cuerpo = Polygon(np.zeros((4, 2)), closed=True, fc="tab:orange", ec="k", alpha=0.55)
    ruedas = [Polygon(np.zeros((4, 2)), closed=True, fc="k") for _ in range(4)]
    ax.add_patch(cuerpo); [ax.add_patch(rw) for rw in ruedas]
    sens = ax.scatter([0, 0], [0, 0], s=40, c=["w", "w"], edgecolors="k", zorder=5)
    rastro_ad, = ax.plot([], [], ".", ms=2, color="tab:blue")
    rastro_at, = ax.plot([], [], ".", ms=2, color="tab:red")
    texto = ax.text(0.02, 0.98, "", transform=ax.transAxes, va="top", family="monospace", fontsize=9,
                    bbox=dict(fc="white", alpha=0.8))
    ax.set_title(f"{titulo}: {'COMPLETÓ' if ok else 'se salió'} en {cuadros[-1]['t']} pasos")
    xs_ad, ys_ad, xs_at, ys_at = [], [], [], []
    margen = 0.35

    def actualizar(i):
        f = cuadros[i]
        cu, rw, se = _forma_carro(f["x"], f["y"], f["th"], f["delta"], env.L)
        cuerpo.set_xy(cu)
        for p, pts in zip(ruedas, rw): p.set_xy(pts)
        sens.set_offsets(se)
        sens.set_facecolors([str(1 - f["l"]), str(1 - f["r"])])     # negro = sobre la cinta
        sx, sy = se[0][0] / 2 + se[1][0] / 2, se[0][1] / 2 + se[1][1] / 2
        (xs_ad if NOMBRES[f["a"]].startswith("adelante") else xs_at).append(sx)
        (ys_ad if NOMBRES[f["a"]].startswith("adelante") else ys_at).append(sy)
        rastro_ad.set_data(xs_ad, ys_ad); rastro_at.set_data(xs_at, ys_at)
        bif = "" if not f["bif"] else f"\nbifurcación: rama {'izq' if f['bif'] > 0 else 'der'}"
        texto.set_text(f"t = {f['t'] * C.DT:5.1f} s\nacción: {NOMBRES[f['a']]}\n"
                       f"sensores: izq {f['l']:.2f}  der {f['r']:.2f}"
                       f"{'  PERDIDA' if f['perdida'] else ''}{bif}")
        if zoom:
            ax.set_xlim(f["x"] - margen, f["x"] + margen); ax.set_ylim(f["y"] - margen, f["y"] + margen)
        return [cuerpo, *ruedas, sens, rastro_ad, rastro_at, texto]

    anim = FuncAnimation(fig, actualizar, frames=len(cuadros), interval=1000 / fps, blit=False, repeat=False)
    if gif:
        anim.save(gif, writer=PillowWriter(fps=fps))
        plt.close(fig)
    else:
        plt.show()
    return ok, cuadros[-1]["t"]
