"""Pruebas del conductor predictivo contra la regla de 3 tiempos y la tabla Q.

    py probar_predictivo.py ajustar            # barrido rápido de parámetros del predictivo
    py probar_predictivo.py todo               # todos los escenarios -> pruebas_predictivo/resultados.json y resultados_tablas.md
    py probar_predictivo.py todo --pistas 40   # más rápido
    py probar_predictivo.py reales --pistas 50 # con las medidas reales (V, ruedas, aviso de bifurcación)
    py probar_predictivo.py imagenes           # una imagen de cada forma de fallar (pruebas_predictivo/*.png)
    py probar_predictivo.py ver --escenario esquinas --conductor predictivo --semilla 3

Cada pista i usa Env(semilla + 1000*i), así todos los conductores manejan exactamente las mismas
pistas con las mismas medidas (comparación pareada). Las métricas son las de simulador.evaluate
más los cambios de giro por segundo (microajustes) y la causa de cada falla: 'salió' (se alejó
> OFF_MAX de la cinta), 'al revés' (dio media vuelta y regresó más de 30 cm por la pista),
'perdida' (más de 6 s sin ver la línea) o 'tiempo' (150 s sin terminar: normalmente un ciclo
adelante/atrás que no avanza).
No modifica ningún archivo del proyecto: las velocidades y tiempos de dirección de los
escenarios de sensibilidad se cambian solo en memoria (setattr sobre config_carro).
"""
import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import config_carro as C
from comun import ACTIONS, ConductorConBifurcacion, conductor_regla, conductor_tabla
from conductor_predictivo import VARIANTES, crear
from simulador import Env, Pista, make_track

CARPETA = "pruebas_predictivo"
PASOS_BIF = int(C.BIF_SEG / C.DT)
TABLA = "q_tabla.npy"


# ======================================================================
#  Pistas armadas a mano
# ======================================================================
class Constructor:
    """Mismas piezas que simulador.make_track, pero en el orden que uno quiera."""

    def __init__(self, rng, ds=C.DS):
        self.rng, self.ds = rng, ds
        self.pts = [(0.0, 0.0)]; self.alt = [(0.0, 0.0)]; self.bifs = []
        self.x = self.y = self.th = 0.0
        self.espejo = None; self.quitar = []

    def _punto(self):
        p = (self.x, self.y); self.pts.append(p)
        if self.espejo is None:
            self.alt.append(p)
        else:
            (x0, y0), (ux, uy), (nx, ny) = self.espejo
            rx, ry = p[0] - x0, p[1] - y0
            a, b = rx * ux + ry * uy, rx * nx + ry * ny
            self.alt.append((x0 + a * ux - b * nx, y0 + a * uy - b * ny))

    def recta(self, d):
        for _ in range(int(d / self.ds)):
            self.x += self.ds * math.cos(self.th); self.y += self.ds * math.sin(self.th); self._punto()
        return self

    def arco(self, r, grados, s):
        ang = math.radians(grados)
        for _ in range(int(r * ang / self.ds)):
            self.th += s * self.ds / r
            self.x += self.ds * math.cos(self.th); self.y += self.ds * math.sin(self.th); self._punto()
        return self

    def esquina(self, grados, s, jitter=C.ESQUINA_JITTER_GRADOS):
        """Esquina en punta (con radio de hasta 2 cm al azar, como en el simulador)."""
        g = grados + self.rng.uniform(-jitter, jitter)
        r = self.rng.uniform(0, C.ESQUINA_RADIO_MAX)
        if r * math.radians(g) < self.ds:
            self.th += s * math.radians(g)
        else:
            self.arco(r, g, s)
        return self

    def bifurcacion(self, fin=0.15):
        self.recta(0.10)
        th0 = self.th
        self.espejo = ((self.x, self.y), (math.cos(th0), math.sin(th0)), (-math.sin(th0), math.cos(th0)))
        i0 = len(self.pts)
        a = math.radians(C.BIF_ANGULO_GRADOS) / 2
        ancho = self.rng.uniform(C.BIF_ANCHO_MIN, C.BIF_ANCHO_MAX)
        d_div = (ancho / 2) / math.sin(a)
        self.th = th0 + a; self.recta(d_div)
        self.th = th0; self.recta(self.rng.uniform(C.BIF_LARGO_MIN, C.BIF_LARGO_MAX))
        im = (i0 + len(self.pts)) // 2
        self.th = th0 - a; self.recta(d_div)
        self.th = th0; self.espejo = None
        self.bifs.append((i0, im, len(self.pts) - 1))
        return self.recta(fin)

    def hueco(self, largo):
        """Tramo recto SIN cinta (se borra al final)."""
        i0 = len(self.pts); self.recta(largo); self.quitar.append((i0, len(self.pts)))
        return self

    def pista(self):
        pts, alt = list(self.pts), list(self.alt)
        assert not (self.quitar and self.bifs), "huecos y bifurcaciones juntos no está soportado"
        for i0, i1 in reversed(self.quitar):
            del pts[i0:i1]; del alt[i0:i1]
        return Pista(pts, alt, self.bifs)


def _lado(rng):
    return rng.choice([-1, 1])


def pista_s90(rng):
    """S: esquinas de 90° alternando el sentido, con rectas de 15 a 30 cm."""
    k = Constructor(rng).recta(0.4); s = _lado(rng)
    for _ in range(6):
        k.esquina(90, s).recta(rng.uniform(0.15, 0.30)); s = -s
    return k.recta(0.3).pista()


def pista_s45(rng):
    """S: esquinas de 45° alternando el sentido."""
    k = Constructor(rng).recta(0.4); s = _lado(rng)
    for _ in range(6):
        k.esquina(45, s).recta(rng.uniform(0.15, 0.30)); s = -s
    return k.recta(0.3).pista()


def pista_s_mixta(rng):
    """S con 90° y 45° seguidas en sentidos opuestos (90 a un lado, 45 al otro...)."""
    k = Constructor(rng).recta(0.4); s = _lado(rng)
    for i in range(6):
        k.esquina(90 if i % 2 == 0 else 45, s).recta(rng.uniform(0.12, 0.25)); s = -s
    return k.recta(0.3).pista()


def pista_u(rng):
    """U angosta: dos de 90° al mismo lado separadas 8 a 12 cm; luego otra U al otro lado."""
    k = Constructor(rng).recta(0.4); s = _lado(rng)
    for _ in range(2):
        k.esquina(90, s).recta(rng.uniform(0.08, 0.12)).esquina(90, s).recta(0.35); s = -s
    return k.recta(0.2).pista()


def pista_recta_corta(rng):
    """Esquinas de 45°/90° al azar con rectas de solo 5 a 8 cm entre ellas."""
    k = Constructor(rng).recta(0.4)
    for _ in range(5):
        k.esquina(rng.choice([45, 90]), _lado(rng)).recta(rng.uniform(0.05, 0.08))
    return k.recta(0.4).pista()


def pista_bif_esquina(rng):
    """Bifurcación en V y, a 2-5 cm de donde se cierra, una esquina de 45° o 90°."""
    k = Constructor(rng).recta(0.4)
    for _ in range(3):
        k.bifurcacion(fin=rng.uniform(0.02, 0.05)).esquina(rng.choice([45, 90]), _lado(rng)).recta(0.35)
    return k.recta(0.2).pista()


def pista_hueco_recta(rng):
    """Huecos de 2 a 5 cm en rectas, con esquinas de 45° entre ellas (la última corrección
    antes del hueco deja un 'lado' recordado que puede engañar a la predicción)."""
    k = Constructor(rng).recta(0.4)
    for _ in range(4):
        k.recta(rng.uniform(0.10, 0.25)).hueco(rng.uniform(0.02, 0.05)).recta(0.15)
        k.esquina(45, _lado(rng)).recta(0.10)
    return k.recta(0.3).pista()


def pista_hueco_esquina(rng):
    """Hueco de 2 a 4 cm justo después de una esquina de 45° (2-6 cm después)."""
    k = Constructor(rng).recta(0.4)
    for _ in range(4):
        k.esquina(45, _lado(rng)).recta(rng.uniform(0.02, 0.06)).hueco(rng.uniform(0.02, 0.04)).recta(0.30)
    return k.recta(0.3).pista()


PISTAS_A_MANO = {
    "S 90°": pista_s90, "S 45°": pista_s45, "S 90°/45°": pista_s_mixta, "U angosta": pista_u,
    "recta corta": pista_recta_corta, "bif + esquina": pista_bif_esquina,
    "hueco en recta": pista_hueco_recta, "hueco tras esquina": pista_hueco_esquina,
}


# ======================================================================
#  Escenarios
# ======================================================================
def escenarios():
    """nombre -> dict(pista=str|función, aleatorio=bool, cambios={atributo de config: valor})."""
    E = {}
    for p in ["curvas", "esquinas", "foto", "mixta"]:
        E[p] = dict(pista=p, aleatorio=False)
        E[p + " (aleatorio)"] = dict(pista=p, aleatorio=True)
    for nombre in PISTAS_A_MANO:
        E[nombre] = dict(pista=nombre, aleatorio=False)
        E[nombre + " (aleatorio)"] = dict(pista=nombre, aleatorio=True)
    # velocidad: la reversa cambia en la misma proporción que en config_carro.py
    razon = C.V_REVERSA / C.V
    for v in (0.15, 0.20, 0.25, 0.30, C.V):
        for p in ("foto", "esquinas"):
            E[f"V={v:.2f} {p}"] = dict(pista=p, aleatorio=False, cambios=dict(V=v, V_REVERSA=v * razon))
    # ángulo máximo de las ruedas (radio de giro)
    for g in (C.DMAX_GRADOS, 18, 22, 26, 30):
        for p in ("foto", "esquinas"):
            E[f"ruedas {g:g}° {p}"] = dict(pista=p, aleatorio=False, cambios=dict(DMAX_GRADOS=g))
    # velocidad y ángulo juntos (cambio mecánico + PWM más bajo)
    for v, g in ((0.25, 22), (0.25, 30), (0.30, 22)):
        for p in ("foto", "foto (aleatorio)"):
            E[f"V={v:.2f} + ruedas {g}° {p}"] = dict(pista=p.split()[0], aleatorio="aleatorio" in p,
                                                    cambios=dict(V=v, V_REVERSA=v * razon, DMAX_GRADOS=g))
    # anticipación del aviso de bifurcación (cámara / marca de color)
    for ant in (0.15, 0.30, 0.50):
        for p in ("foto (aleatorio)", "mixta (aleatorio)"):
            E[f"aviso {ant * 100:.0f} cm {p}"] = dict(pista=p.split()[0], aleatorio=True,
                                                       cambios=dict(BIF_ANTICIPO=ant))
    for f in (0.5, 1.0, 2.0, 3.0):
        for p in ("foto", "esquinas"):
            E[f"dirección x{f:g} {p}"] = dict(pista=p, aleatorio=False, cambios=dict(
                T_DIRECCION_TOPE=C.T_DIRECCION_TOPE * f, T_DIRECCION_CENTRO=C.T_DIRECCION_CENTRO * f))
    return E


# ======================================================================
#  Conductores
# ======================================================================
_TABLA = None


def _cargar_tabla():
    global _TABLA
    if _TABLA is None:
        import contextlib, io
        from entrenar import cargar_tabla
        with contextlib.redirect_stdout(io.StringIO()):
            _TABLA = cargar_tabla(TABLA)
    return _TABLA


def fabricar(nombre, params=None):
    """Conductor ya envuelto con la maniobra de bifurcación.
    'nombre+v2' usa bifurcacion_v2.ConductorBifurcacionV2 (params["bif"] = sus parámetros)."""
    params = dict(params or {})
    bif = params.pop("bif", None)
    v2 = nombre.endswith("+v2")
    nombre = nombre[:-3] if v2 else nombre
    if nombre == "regla":
        base = conductor_regla
    elif nombre == "tabla":
        base = conductor_tabla(_cargar_tabla()[0])
    else:
        base = crear(nombre, **params)
    if v2:
        from bifurcacion_v2 import ConductorBifurcacionV2
        return ConductorBifurcacionV2(base, **(bif or {})), base
    return ConductorConBifurcacion(base, int(C.BIF_SEG / C.DT)), base


def version_estado():
    return _cargar_tabla()[1]


# ======================================================================
#  Evaluación
# ======================================================================
def _nueva_pista(esc, i, semilla):
    p = esc["pista"]
    if p in PISTAS_A_MANO:
        import random
        return PISTAS_A_MANO[p](random.Random(semilla + 7919 * i + 13))
    return None


def correr(pol, base, esc, i, semilla, guardar=False):
    """Una pista. Devuelve (env, ok, causa, pasos en reversa)."""
    env = Env(semilla + 1000 * i, esc["aleatorio"], pista=(esc["pista"] if esc["pista"] not in PISTAS_A_MANO
                                                             else C.TIPO_PISTA),
              version_estado=version_estado())
    env.reset(pista=_nueva_pista(esc, i, semilla))
    pol.reiniciar()
    if hasattr(base, "reiniciar"): base.reiniciar()
    done = ok = False; rev = 0; avisos = []; cambios = 0; giro_prev = 0; idx_max = env.idx
    while not done:
        a = pol(env.perc); rev += ACTIONS[a][0] < 0
        cambios += ACTIONS[a][1] != giro_prev; giro_prev = ACTIONS[a][1]
        _, _, done, ok = env.step(a)
        idx_max = max(idx_max, env.idx)
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif)
            if guardar: avisos.append((env.camino[-1], env.aviso_bif))
    if ok: causa = "ok"
    elif idx_max - env.idx > 0.3 / C.DS: causa = "al revés"      # dio media vuelta y regresó por la pista
    elif env.off > C.OFF_MAX: causa = "salió"
    elif env.lost > C.LOST_MAX: causa = "perdida"
    else: causa = "tiempo"
    env.avisos = avisos; env.cambios_giro = cambios
    return env, ok, causa, rev


def evaluar(conductor, esc_nombre, n, semilla=999, params=None):
    esc = escenarios()[esc_nombre]
    viejos = {k: getattr(C, k) for k in esc.get("cambios", {})}
    for k, v in esc.get("cambios", {}).items(): setattr(C, k, v)
    try:
        pol, base = fabricar(conductor, params)
        okc = rev = tot = 0; prog = 0.0; pasos_ok = []; bif_ok = bif_n = bif_tot = 0
        causas = {"ok": 0, "salió": 0, "al revés": 0, "perdida": 0, "tiempo": 0}; fallas = []; cambios = 0
        for i in range(n):
            env, ok, causa, r = correr(pol, base, esc, i, semilla)
            okc += ok; rev += r; tot += env.t; cambios += env.cambios_giro; prog += env.idx / len(env.tr); causas[causa] += 1
            if ok: pasos_ok.append(env.t)
            else: fallas.append((i, causa, round(env.idx / len(env.tr), 2)))
            for lado, tomada in zip(env.bif_lado, env.bif_tomada):
                bif_tot += 1
                if tomada != 0:
                    bif_n += 1; bif_ok += lado == tomada
    finally:
        for k, v in viejos.items(): setattr(C, k, v)
    return dict(conductor=conductor, escenario=esc_nombre, n=n,
                completadas=round(okc / n, 3), avance=round(prog / n, 3),
                reversa=round(rev / max(1, tot), 3),
                pasos=(round(float(np.mean(pasos_ok))) if pasos_ok else None),
                rama=(round(bif_ok / bif_n, 3) if bif_n else None),
                # rama pedida contando también las bifurcaciones a las que no llegó (como falla)
                rama_total=(round(bif_ok / bif_tot, 3) if bif_tot else None),
                cambios_seg=round(cambios / max(1, tot) / C.DT, 2), causas=causas, fallas=fallas)


def _pct(x):
    return "-" if x is None else f"{x:.0%}"


def _trabajo(args):
    return evaluar(*args)


def en_paralelo(trabajos, procesos=None):
    t = time.time(); res = []
    with ProcessPoolExecutor(procesos or os.cpu_count()) as ex:
        for k, r in enumerate(ex.map(_trabajo, trabajos), 1):
            res.append(r)
            print(f"  [{k}/{len(trabajos)} {time.time() - t:5.0f} s] {r['escenario']:<28} {r['conductor']:<12} "
                  f"completa {r['completadas']:6.1%}  avance {r['avance']:6.1%}  reversa {r['reversa']:5.1%}  "
                  f"pasos {r['pasos'] or '-':>5}  rama {_pct(r['rama']):>4}  "
                  f"{r['causas']}", flush=True)
    return res


# ======================================================================
#  Dibujo
# ======================================================================
def dibujar(conductor, esc_nombre, i, ruta, semilla=999, titulo="", params=None, zoom=0.35, en_bif=False):
    """en_bif=True: el acercamiento se centra en la primera bifurcación donde tomó la rama equivocada."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def dibujar_pista(ax, pista):
        """Como visual.dibujar_pista, pero corta la línea donde hay un hueco en la cinta."""
        cortes = np.where(np.linalg.norm(np.diff(pista.pts, axis=0), axis=1) > 3 * C.DS)[0] + 1
        for tramo in np.split(pista.pts, cortes):
            ax.plot(tramo[:, 0], tramo[:, 1], color="0.15", lw=3, alpha=0.35, solid_capstyle="butt")
        for i0, _, i1 in pista.bifs:
            ax.plot(pista.alt[i0:i1 + 1, 0], pista.alt[i0:i1 + 1, 1], color="0.15", lw=3, alpha=0.35)
        ax.set_aspect("equal")

    esc = escenarios()[esc_nombre]
    viejos = {k: getattr(C, k) for k in esc.get("cambios", {})}
    for k, v in esc.get("cambios", {}).items(): setattr(C, k, v)
    try:
        pol, base = fabricar(conductor, params)
        env, ok, causa, _ = correr(pol, base, esc, i, semilla, guardar=True)
    finally:
        for k, v in viejos.items(): setattr(C, k, v)
    cam = np.array(env.camino)
    fig, axs = plt.subplots(1, 2, figsize=(14, 7))
    for k, ax in enumerate(axs):
        dibujar_pista(ax, env.tr)
        sel = slice(None) if k == 0 else slice(max(0, len(cam) - 250), None)
        c = cam[sel]
        for d, color, et in ((1, "tab:blue", "adelante"), (-1, "tab:red", "reversa")):
            m = c[:, 2] == d
            ax.scatter(c[m, 0], c[m, 1], s=3 if k == 0 else 6, color=color, label=et)
        for (x, y, _), lado in env.avisos:
            ax.annotate(f"aviso: rama {'izq' if lado > 0 else 'der'}", (x, y), fontsize=8, color="tab:green")
        ax.plot(cam[-1, 0], cam[-1, 1], "kx", ms=10)
    x, y = cam[-1, 0], cam[-1, 1]
    mal = [f for f, (l, t) in enumerate(zip(env.bif_lado, env.bif_tomada)) if t != 0 and t != l]
    if en_bif and mal:
        i0, im, i1 = env.tr.bifs[mal[0]]
        x, y = env.tr.pts[im]
        cerca = np.hypot(cam[:, 0] - x, cam[:, 1] - y) < 2 * zoom
        axs[1].cla(); dibujar_pista(axs[1], env.tr)
        axs[1].scatter(cam[cerca, 0], cam[cerca, 1], s=6, c=np.where(cam[cerca, 2] > 0, "tab:blue", "tab:red"))
        for (ax_, ay_, _), lado in env.avisos:
            axs[1].annotate(f"aviso: rama {'izq' if lado > 0 else 'der'}", (ax_, ay_), fontsize=8, color="tab:green")
        lado = env.bif_lado[mal[0]]
        axs[1].set_title(f"acercamiento a la V: pidió la rama {'izquierda' if lado > 0 else 'derecha'} "
                         f"y tomó la otra", fontsize=10)
    else:
        axs[1].set_title("acercamiento: últimos 250 pasos (x = dónde terminó)", fontsize=10)
    axs[1].set_xlim(x - zoom, x + zoom); axs[1].set_ylim(y - zoom, y + zoom)
    axs[0].legend(loc="best", fontsize=8)
    ramas = ""
    if env.tr.bifs:
        bien = sum(l == t for l, t in zip(env.bif_lado, env.bif_tomada))
        ramas = f", rama pedida {bien}/{len(env.tr.bifs)}"
    estado = {"ok": "COMPLETÓ", "salió": "SE SALIÓ", "al revés": "DIO MEDIA VUELTA", "perdida": "PERDIÓ LA LÍNEA 6 s",
              "tiempo": "SE ATASCÓ (150 s)"}[causa]
    fig.suptitle(f"{titulo}\n'{conductor}', escenario '{esc_nombre}', pista {i}: {estado} en {env.t} pasos "
                 f"({env.t * C.DT:.1f} s){ramas}", fontsize=11)
    fig.savefig(ruta, dpi=90, bbox_inches="tight"); plt.close(fig)
    return causa


# ======================================================================
#  Comandos
# ======================================================================
CONDUCTORES_BASE = ["regla", "tabla"]


def cmd_ajustar(a):
    """Barrido de parámetros del predictivo (uno a la vez) en los escenarios que más importan."""
    escs = ["esquinas", "esquinas (aleatorio)", "foto (aleatorio)", "mixta (aleatorio)",
            "S 90°/45° (aleatorio)", "U angosta (aleatorio)", "hueco en recta (aleatorio)",
            "bif + esquina (aleatorio)", "S 90° (aleatorio)", "recta corta (aleatorio)"]
    combos = {v: {} for v in VARIANTES}
    for k, v in [("busqueda", 0), ("busqueda", 10), ("pasos_agudo", 2), ("pasos_agudo", 5),
                 ("pasos_tope", 2), ("pasos_tope", 8), ("hueco", 0), ("hueco", 6), ("voltear", 3),
                 ("voltear", 12), ("extra_reversa", 2), ("extra_prop", 0.5), ("margen_reversa", 12),
                 ("salir_otro", 2), ("u_e", 0.2), ("umbral", 0.3)]:
        combos[f"predictivo {k}={v}"] = {k: v}
    trabajos = [(c, e, a.pistas) for e in escs for c in CONDUCTORES_BASE]
    trabajos += [(nombre.split(" ")[0] if nombre not in VARIANTES else nombre, e, a.pistas, 999, p)
                 for e in escs for nombre, p in combos.items()]
    res = en_paralelo(trabajos)
    k = len(escs) * len(CONDUCTORES_BASE)
    for e in escs:
        for nombre in combos:
            res[k]["conductor"] = nombre; k += 1
    os.makedirs(CARPETA, exist_ok=True)
    with open(os.path.join(CARPETA, "ajuste.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print("\nCompletadas por variante (promedio y por escenario):")
    print(" " * 34 + "  ".join(e[:8] for e in escs))
    for nom in CONDUCTORES_BASE + list(combos):
        rs = [r for r in res if r["conductor"] == nom]
        print(f"  {nom:<26} {np.mean([r['completadas'] for r in rs]):6.1%}  "
              + "  ".join(f"{r['completadas']:8.0%}" for r in rs))


def cmd_todo(a):
    conds = CONDUCTORES_BASE + a.variantes
    escs = list(escenarios())
    if a.solo:
        escs = [e for e in escs if any(s in e for s in a.solo)]
    trabajos = [(c, e, a.pistas) for e in escs for c in conds]
    res = en_paralelo(trabajos)
    os.makedirs(CARPETA, exist_ok=True)
    ruta = os.path.join(CARPETA, a.salida)
    meta = dict(fecha=time.strftime("%Y-%m-%d %H:%M"), pistas=a.pistas,
                medidas={k: getattr(C, k) for k in ["V", "V_REVERSA", "T_DIRECCION_TOPE",
                                                     "T_DIRECCION_CENTRO", "SX", "SY", "ANCHO_LINEA",
                                                     "SIG", "L", "DMAX_GRADOS"]},
                variantes={v: VARIANTES[v] for v in a.variantes})
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(dict(meta=meta, resultados=res), f, indent=1, ensure_ascii=False)
    escribir_tablas(res, conds, os.path.join(CARPETA, os.path.splitext(a.salida)[0] + "_tablas.md"))
    print(f"\nGuardado en {ruta}")


def escribir_tablas(res, conds, ruta):
    por = {(r["escenario"], r["conductor"]): r for r in res}
    escs = list(dict.fromkeys(r["escenario"] for r in res))
    lineas = ["| Escenario | Conductor | Completadas | Avance | % reversa | Pasos | Rama (llegó / total) | Cambios de giro/s | "
              "Fallas (salió/al revés/perdida/atascado) |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for e in escs:
        for c in conds:
            r = por.get((e, c))
            if r is None: continue
            k = r["causas"]
            lineas.append(f"| {e} | {c} | {r['completadas']:.0%} | {r['avance']:.0%} | {r['reversa']:.0%} | "
                          f"{r['pasos'] or '-'} | {_pct(r['rama'])} / {_pct(r.get('rama_total'))} | {r['cambios_seg']} | "
                          f"{k['salió']}/{k['al revés']}/{k['perdida']}/{k['tiempo']} |")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")


def buscar(conductor, esc_nombre, causas, desde=0, hasta=100, semilla=999, params=None, ademas=None):
    """Primera pista (índice) en la que `conductor` termina con alguna de `causas`.
    `ademas` = (conductor, causa): además exige que ese otro conductor termine así en la misma pista."""
    esc = escenarios()[esc_nombre]
    viejos = {k: getattr(C, k) for k in esc.get("cambios", {})}
    for k, v in esc.get("cambios", {}).items(): setattr(C, k, v)
    try:
        pol, base = fabricar(conductor, params)
        otro = fabricar(ademas[0]) if ademas else None
        for i in range(desde, hasta):
            if correr(pol, base, esc, i, semilla)[2] in causas:
                if otro is None or correr(*otro, esc, i, semilla)[2] == ademas[1]:
                    return i
    finally:
        for k, v in viejos.items(): setattr(C, k, v)
    return None


# (archivo, conductor, escenario, causas buscadas, título, ademas)
EJEMPLOS = [
    ("ok_regla_atascada.png", "regla", "esquinas", ("tiempo",),
     "Dónde funciona: la regla se queda en un ciclo adelante/atrás que no gira", ("predictivo", "ok")),
    ("ok_predictivo_misma_pista.png", "predictivo", "esquinas", None,
     "... y el predictivo, en la misma pista, sostiene el giro y la completa", None),
    ("falla_hueco_sin_deteccion.png", "memoria", "hueco en recta", ("salió", "al revés", "tiempo"),
     "Falla 1: hueco en la cinta -> gira al tope hacia el lado recordado y se va", None),
    ("falla_lado_equivocado.png", "sin voltear", "S 90° (aleatorio)", ("salió",),
     "Falla 2: recordó el lado equivocado y, comprometido, retrocede hacia afuera", None),
    ("falla_busca_adelante.png", "predictivo", "esquinas (aleatorio)", ("salió",),
     "Falla 3: se sale durante la maniobra en esquinas encadenadas (> 90° en poco espacio)", None),
    ("falla_va_y_viene.png", "predictivo", "esquinas", ("al revés",),
     "Falla 4: va y viene entre dos esquinas / da media vuelta y regresa por la pista", None),
    ("falla_ciclo_u.png", "predictivo", "U angosta (aleatorio)", ("tiempo",),
     "Falla 5: ciclo sin fin en una U angosta (8-12 cm entre esquinas)", None),
    ("falla_hueco_tras_esquina.png", "predictivo", "hueco tras esquina (aleatorio)", ("salió", "al revés", "tiempo"),
     "Falla 6: hueco justo después de una esquina (no se distingue de la esquina)", None),
]


# Con las medidas reales (se guardan con el prefijo reales_; las de arriba son de las medidas viejas)
EJEMPLOS_REALES = [
    ("reales_serrucho.png", "predictivo", "foto", ("ok",),
     "Medidas reales: completa, pero cada esquina es un serrucho adelante/atrás (mucha reversa)", None),
    ("reales_rama_equivocada.png", "predictivo", "foto", "rama",
     "Medidas reales: llega a la V todavía saliendo de la esquina y toma la rama contraria", None),
    ("reales_se_sale.png", "predictivo", "foto (aleatorio)", ("salió", "al revés", "tiempo"),
     "Medidas reales con variación: falla (atascado, al revés o fuera) en una esquina", None),
]


def _primera_rama_mal(cond, esc_nombre, hasta, semilla=999):
    esc = escenarios()[esc_nombre]
    pol, base = fabricar(cond)
    for i in range(hasta):
        env = correr(pol, base, esc, i, semilla)[0]
        if any(t != 0 and t != l for l, t in zip(env.bif_lado, env.bif_tomada)):
            return i
    return None


def cmd_imagenes(a):
    os.makedirs(CARPETA, exist_ok=True)
    semilla_previa = None
    for archivo, cond, esc, causas, titulo, ademas in (EJEMPLOS_REALES if a.reales else EJEMPLOS):
        if causas is None:
            i = semilla_previa
        elif causas == "rama":
            i = _primera_rama_mal(cond, esc, a.pistas)
        else:
            i = buscar(cond, esc, causas, hasta=a.pistas, ademas=ademas)
        if i is None:
            print(f"  {archivo}: no se encontró ningún caso en {a.pistas} pistas"); continue
        semilla_previa = i
        ruta = os.path.join(CARPETA, archivo)
        causa = dibujar(cond, esc, i, ruta, titulo=titulo, en_bif=(causas == "rama"))
        print(f"  {archivo}: '{cond}' en '{esc}' pista {i} -> {causa}", flush=True)


def cmd_reales(a):
    """Evaluación con las medidas reales: pistas con todos los conductores; sensibilidad
    (velocidad, ángulo de ruedas, anticipación del aviso) solo con regla y predictivo."""
    todos = list(escenarios())
    pistas = [e for e in todos if not e.startswith(("V=", "ruedas", "aviso", "dirección"))]
    sens = [e for e in todos if e.startswith(("V=", "ruedas", "aviso"))]
    conds_a = ["regla", "tabla", "memoria+", "sin preparar", "predictivo", "predictivo+v2"]
    conds_b = ["regla", "predictivo", "predictivo+v2"]
    trabajos = [(c, e, a.pistas) for e in pistas for c in conds_a]
    trabajos += [(c, e, a.pistas) for e in sens for c in conds_b]
    res = en_paralelo(trabajos)
    os.makedirs(CARPETA, exist_ok=True)
    meta = dict(fecha=time.strftime("%Y-%m-%d %H:%M"), pistas=a.pistas,
                medidas={k: getattr(C, k) for k in ["V", "V_REVERSA", "T_DIRECCION_TOPE", "T_DIRECCION_CENTRO",
                                                     "DMAX_GRADOS", "VAR_DMAX_DERECHA", "VAR_V", "SX", "SY",
                                                     "ANCHO_LINEA", "SIG", "L", "BIF_ANTICIPO"]},
                variantes=VARIANTES)
    ruta = os.path.join(CARPETA, "resultados_reales.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(dict(meta=meta, resultados=res), f, indent=1, ensure_ascii=False)
    escribir_tablas(res, conds_a, os.path.join(CARPETA, "resultados_reales_tablas.md"))
    print(f"\nGuardado en {ruta}")


def cmd_ver(a):
    os.makedirs(CARPETA, exist_ok=True)
    ruta = a.salida or os.path.join(CARPETA, f"ver_{a.conductor}_{a.semilla}.png")
    causa = dibujar(a.conductor, a.escenario, a.semilla, ruta)
    print(f"{causa}. Dibujo en {ruta}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ajustar"); s.add_argument("--pistas", type=int, default=40); s.set_defaults(f=cmd_ajustar)
    s = sub.add_parser("todo"); s.add_argument("--pistas", type=int, default=80)
    s.add_argument("--variantes", nargs="+", default=list(VARIANTES))
    s.add_argument("--solo", nargs="*", help="solo escenarios cuyo nombre contenga alguno de estos textos")
    s.add_argument("--salida", default="resultados.json")
    s.set_defaults(f=cmd_todo)
    s = sub.add_parser("reales", help="evaluación con las medidas reales de config_carro.py")
    s.add_argument("--pistas", type=int, default=50); s.set_defaults(f=cmd_reales)
    s = sub.add_parser("imagenes"); s.add_argument("--pistas", type=int, default=100)
    s.add_argument("--reales", action="store_true", help="ejemplos con las medidas reales (reales_*.png)")
    s.set_defaults(f=cmd_imagenes)
    s = sub.add_parser("ver"); s.add_argument("--escenario", default="esquinas")
    s.add_argument("--conductor", default="predictivo"); s.add_argument("--semilla", type=int, default=0)
    s.add_argument("--salida"); s.set_defaults(f=cmd_ver)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
