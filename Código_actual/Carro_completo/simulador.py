"""Simulador del carrito seguidor de línea + entrenamiento Q-learning.

Basado en el simulador del plan, con:
  * medidas en config_carro.py (las del carro real),
  * el estado calculado con comun.Percepcion (el mismo código que corre en la Pi),
  * dirección con motor DC: tarda en llegar al tope y en volver al centro,
  * cinta con ancho real y dos sensores que quedan sobre ella al ir centrado,
  * pistas con curvas, esquinas de 45°/90°, octágono tipo la pista real y
    bifurcaciones en V (dos ramas que se vuelven a unir),
  * opción `aleatorio`: cada pista con medidas un poco distintas, para que la
    tabla aguante en el carro real.
"""
import math
import random
from collections import deque

import numpy as np

import config_carro as C
from comun import ACTIONS, NA, NS, VERSION_ESTADO, Percepcion, conductor_tabla


# ======================================================================
#  Pistas
# ======================================================================
class Pista:
    """Puntos de la pista cada DS metros.
    `pts` es la rama izquierda en las bifurcaciones y `alt` la derecha
    (fuera de las bifurcaciones son iguales). `bifs` = lista de (inicio, mitad, fin)."""

    def __init__(self, pts, alt, bifs):
        self.pts = np.array(pts); self.alt = np.array(alt); self.bifs = bifs
        self.en_bif = np.zeros(len(pts), bool)
        for i0, _, i1 in bifs:
            self.en_bif[i0:i1 + 1] = True

    def __len__(self):
        return len(self.pts)


def make_track(rng, tipo=C.TIPO_PISTA, ds=C.DS):
    pts = [(0.0, 0.0)]; alt = [(0.0, 0.0)]; bifs = []
    st = {'x': 0.0, 'y': 0.0, 'th': 0.0}
    espejo = [None]          # (P0, u, n) mientras se dibuja una bifurcación

    def punto():
        p = (st['x'], st['y']); pts.append(p)
        if espejo[0] is None:
            alt.append(p)
        else:                                    # la rama derecha es el reflejo de la izquierda
            (x0, y0), (ux, uy), (nx, ny) = espejo[0]
            rx, ry = p[0] - x0, p[1] - y0
            a, b = rx * ux + ry * uy, rx * nx + ry * ny
            alt.append((x0 + a * ux - b * nx, y0 + a * uy - b * ny))

    def straight(d):
        for _ in range(int(d / ds)):
            st['x'] += ds * math.cos(st['th']); st['y'] += ds * math.sin(st['th']); punto()

    def arc(r, ang, s):
        for _ in range(int(r * ang / ds)):
            st['th'] += s * ds / r
            st['x'] += ds * math.cos(st['th']); st['y'] += ds * math.sin(st['th']); punto()

    def giro(ang, s, r):
        if r * ang < ds:
            st['th'] += s * ang                  # punta exacta
        else:
            arc(r, ang, s)

    def curva():
        arc(rng.uniform(C.RADIO_MIN, C.RADIO_MAX),
            rng.uniform(math.radians(C.ANG_MIN_GRADOS), math.radians(C.ANG_MAX_GRADOS)),
            rng.choice([-1, 1]))
        straight(rng.uniform(0.2, 0.5))

    def esquina(grados=None, s=None, tramo=None):
        g = rng.choice(C.ESQUINAS_GRADOS) if grados is None else grados
        ang = math.radians(g + rng.uniform(-C.ESQUINA_JITTER_GRADOS, C.ESQUINA_JITTER_GRADOS))
        giro(ang, rng.choice([-1, 1]) if s is None else s, rng.uniform(0, C.ESQUINA_RADIO_MAX))
        straight(rng.uniform(C.ESQUINA_TRAMO_MIN, C.ESQUINA_TRAMO_MAX) if tramo is None else tramo)

    def bifurcacion():
        straight(0.10)
        th0 = st['th']
        espejo[0] = ((st['x'], st['y']), (math.cos(th0), math.sin(th0)), (-math.sin(th0), math.cos(th0)))
        i0 = len(pts)
        a = math.radians(C.BIF_ANGULO_GRADOS) / 2
        ancho = rng.uniform(C.BIF_ANCHO_MIN, C.BIF_ANCHO_MAX)
        d_div = (ancho / 2) / math.sin(a)
        st['th'] = th0 + a; straight(d_div)            # se abre la V
        st['th'] = th0; straight(rng.uniform(C.BIF_LARGO_MIN, C.BIF_LARGO_MAX))
        im = (i0 + len(pts)) // 2
        st['th'] = th0 - a; straight(d_div)            # se vuelve a cerrar
        st['th'] = th0
        espejo[0] = None
        bifs.append((i0, im, len(pts) - 1))
        straight(0.15)

    straight(0.4)
    if tipo == "curvas":
        for _ in range(C.SEGMENTOS):
            curva()
    elif tipo == "esquinas":
        for _ in range(C.ESQUINAS_POR_PISTA):
            esquina()
    elif tipo == "foto":
        s = rng.choice([-1, 1]); con_bif = rng.randrange(8)
        for k in range(8):
            g = 90 if rng.random() < C.FOTO_PROB_90 else 45
            lado = rng.uniform(C.FOTO_LADO_MIN, C.FOTO_LADO_MAX)
            if k == con_bif or rng.random() < 0.15:
                esquina(g, s, 0.15); bifurcacion(); straight(max(0.0, lado - 0.6))
            else:
                esquina(g, s, lado)
    elif tipo == "mixta":
        for _ in range(C.ESQUINAS_POR_PISTA):
            u = rng.random()
            if u < 0.3: curva()
            elif u < 0.8: esquina()
            else: bifurcacion()
    else:
        raise ValueError(f"tipo de pista desconocido: {tipo!r}")
    return Pista(pts, alt, bifs)


def radio_giro(L=C.L, dmax_grados=C.DMAX_GRADOS):
    """Radio mínimo de giro del eje trasero, en metros (modelo de bicicleta)."""
    return L / math.tan(math.radians(dmax_grados))


# ======================================================================
#  Entorno
# ======================================================================
class Env:
    def __init__(self, seed=None, aleatorio=False, costo_paso=0.0, pista=C.TIPO_PISTA,
                 version_estado=VERSION_ESTADO):
        self.rng = random.Random(seed)
        self.aleatorio = aleatorio
        self.costo_paso = costo_paso
        self.tipo_pista = pista
        self.perc = Percepcion(version_estado)
        self.tr = None

    # ---- medidas de este intento ------------------------------------
    def _elegir_medidas(self):
        u = lambda f: 1 + self.rng.uniform(-f, f)
        if self.aleatorio:
            self.v_ad = C.V * u(C.VAR_V)
            self.v_at = C.V_REVERSA * u(C.VAR_V)
            self.dmax = math.radians(C.DMAX_GRADOS) * u(C.VAR_DMAX)
            self.dmax_der = self.dmax * (1 - self.rng.uniform(0, C.VAR_DMAX_DERECHA))
            self.L = C.L * u(C.VAR_L)
            self.sig = C.SIG * u(C.VAR_SIG)
            self.t_tope = C.T_DIRECCION_TOPE * u(C.VAR_T_DIRECCION)
            self.t_centro = C.T_DIRECCION_CENTRO * u(C.VAR_T_DIRECCION)
            self.ruido = self.rng.uniform(C.RUIDO, C.RUIDO_MAX)
            self.retardo = self.rng.randint(0, C.RETARDO_MAX)
        else:
            self.v_ad, self.v_at = C.V, C.V_REVERSA
            self.dmax, self.L, self.sig = math.radians(C.DMAX_GRADOS), C.L, C.SIG
            self.dmax_der = self.dmax
            self.t_tope, self.t_centro = C.T_DIRECCION_TOPE, C.T_DIRECCION_CENTRO
            self.ruido, self.retardo = C.RUIDO, 0

    def reset(self, pista=None):
        self._elegir_medidas()
        self.tr = make_track(self.rng, self.tipo_pista) if pista is None else pista
        self.x = 0.0; self.y = 0.0; self.th = 0.0; self.delta = 0.0; self.v_real = 0.0
        self.idx = int(C.SX / C.DS); self.lost = 0; self.t = 0; self.off = 0.0; self.rama = 1
        self.cola = deque([ACTIONS.index((1, 0))] * self.retardo)
        # bifurcaciones: rama que se quiere tomar (1 izq, -1 der), cuándo avisa la "cámara"
        anticipo = int((C.BIF_ANTICIPO) / C.DS)
        self.bif_lado = [self.rng.choice([-1, 1]) for _ in self.tr.bifs]
        self.bif_aviso_idx = [i0 - anticipo for i0, _, _ in self.tr.bifs]
        self.bif_avisada = [False] * len(self.tr.bifs)
        self.bif_tomada = [0] * len(self.tr.bifs)
        self.aviso_bif = None
        self.camino = [self._punto_sensores(1)]
        l, r = self._sense()
        self.perc.reiniciar(l, r)
        return self.perc.estado()

    # ---- sensores ----------------------------------------------------
    def _punto_sensores(self, d):
        """Punto medio entre los dos sensores (para dibujar el recorrido)."""
        return (self.x + C.SX * math.cos(self.th), self.y + C.SX * math.sin(self.th), d)

    def _sense(self):
        c, s = math.cos(self.th), math.sin(self.th)
        lo = max(0, self.idx - 40); hi = min(len(self.tr), self.idx + 60)
        ramas = [self.tr.pts[lo:hi]]
        con_bif = self.tr.en_bif[lo:hi].any()
        if con_bif:
            ramas.append(self.tr.alt[lo:hi])
        sens = [(self.x + C.SX * c - sy * s, self.y + C.SX * s + sy * c) for sy in (C.SY, -C.SY)]
        mejor = None; dmin = [np.inf, np.inf]
        for j, w in enumerate(ramas):
            d = [(w[:, 0] - px) ** 2 + (w[:, 1] - py) ** 2 for px, py in sens]
            tot = d[0] + d[1]; k = int(np.argmin(tot))
            if mejor is None or tot[k] < mejor[0]:
                mejor = (tot[k], k, j)
            dmin = [min(dmin[0], d[0].min()), min(dmin[1], d[1].min())]
        tot_k, k, j = mejor
        self.idx = lo + k                                     # avance sobre la pista
        self.rama = 1 if j == 0 else -1                       # en bifurcación: 1 izq, -1 der
        self.off = math.sqrt(max(0.0, tot_k / 2 - C.SY ** 2))  # distancia sensores-línea
        lect = []
        for dd in dmin:
            dist = max(0.0, math.sqrt(dd) - C.ANCHO_LINEA / 2)
            v = math.exp(-dist ** 2 / self.sig ** 2) + self.rng.gauss(0, self.ruido)
            lect.append(min(1.0, max(0.0, v)))
        self.lect = tuple(lect)
        return lect[0], lect[1]

    def lecturas(self):
        """Lecturas 0..1 del último paso (izquierdo, derecho)."""
        return self.lect

    # ---- un paso ------------------------------------------------------
    def step(self, a):
        # con retardo, el carro ejecuta la orden de hace `retardo` pasos
        self.cola.append(a); a_real = self.cola.popleft()
        d, s = ACTIONS[a_real]
        # motor de dirección: va hacia el tope o el resorte lo regresa, con velocidad limitada
        objetivo = s * (self.dmax if s >= 0 else self.dmax_der)   # a la derecha puede girar menos
        vel = self.dmax / (self.t_tope if s != 0 else self.t_centro)
        paso = max(-vel * C.DT, min(vel * C.DT, objetivo - self.delta))
        self.delta += paso
        # el motor no cambia de velocidad al instante: se acerca a la pedida con constante TAU_MOTOR
        # (0 = instantáneo). Con ráfagas cortas adelante/atrás el carro casi no se mueve.
        v_pedida = d * (self.v_ad if d > 0 else self.v_at)
        tau = getattr(C, "TAU_MOTOR", 0.0)
        if tau > 0:
            self.v_real += (v_pedida - self.v_real) * (1 - math.exp(-C.DT / tau))
        else:
            self.v_real = v_pedida
        v = self.v_real
        self.x += v * math.cos(self.th) * C.DT; self.y += v * math.sin(self.th) * C.DT
        self.th += v / self.L * math.tan(self.delta) * C.DT
        self.camino.append(self._punto_sensores(d))

        old = self.idx
        l, r = self._sense()
        self.perc.actualizar(l, r, a)
        self.t += 1

        # bifurcaciones: aviso de la "cámara" y rama tomada a la mitad
        self.aviso_bif = None
        for f, (i0, im, i1) in enumerate(self.tr.bifs):
            if not self.bif_avisada[f] and self.idx >= self.bif_aviso_idx[f]:
                self.bif_avisada[f] = True; self.aviso_bif = self.bif_lado[f]
            if self.bif_tomada[f] == 0 and self.idx >= im:
                self.bif_tomada[f] = self.rama

        d_ord = ACTIONS[a][0]
        rew = (self.idx - old) * C.DS * 100              # premio por avanzar
        rew -= self.costo_paso                           # (opcional) apurarse
        if d_ord < 0: rew -= 0.2                         # costo por reversa
        if self.perc.is_lost:
            self.lost += 1; rew -= 1
        else:
            self.lost = 0
            if d_ord > 0: rew += 0.5 * (1 - abs(self.perc.e))   # premio por ir centrado
        done = False; ok = False
        if self.idx >= len(self.tr) - 5: rew += 100; done = True; ok = True
        elif self.off > C.OFF_MAX or self.lost > C.LOST_MAX: rew -= 50; done = True   # se salió
        elif self.t >= C.PASOS_MAX: done = True
        return self.perc.estado(), rew, done, ok


# ======================================================================
def train(episodes=3000, seed=0, aleatorio=False, costo_paso=0.0,
          alpha=0.1, gamma=0.98, Q=None, progreso=True, pista=C.TIPO_PISTA,
          version_estado=VERSION_ESTADO, al_episodio=None, alpha_final=0.02,
          validar_cada=500, pistas_validacion=30):
    """Q-learning. Devuelve la MEJOR tabla encontrada, no la última.

    Mientras entrena, la tabla se sigue corrigiendo en cada paso y eso la mantiene andando;
    la tabla 'congelada' puede ser peor y el resultado sube y baja. Por eso:
      * la tasa de aprendizaje baja de `alpha` a `alpha_final` después de la exploración,
      * cada `validar_cada` pistas se prueba la tabla congelada en `pistas_validacion`
        pistas fijas y se guarda la mejor.
    al_episodio(ep, env, ok, recompensa_total, exploracion, Q): se llama al terminar
    cada pista (sirve para dibujar el entrenamiento en vivo y guardar la curva)."""
    env = Env(seed, aleatorio, costo_paso, pista, version_estado); rng = random.Random(seed + 1)
    Q = np.zeros((NS, NA)) if Q is None else Q.copy()
    exitos = deque(maxlen=200)
    mejor_Q, mejor_nota, mejor_ep = Q.copy(), (-1.0, -1.0), 0

    def validar(ep):
        nonlocal mejor_Q, mejor_nota, mejor_ep
        r = evaluate(conductor_tabla(Q), n=pistas_validacion, seed=12345, aleatorio=aleatorio,
                     pista=pista, version_estado=version_estado)
        nota = (r["completadas"], r["avance"])
        nueva = nota > mejor_nota
        if nueva:
            mejor_Q, mejor_nota, mejor_ep = Q.copy(), nota, ep
        if progreso:
            print(f"    prueba de la tabla congelada: completa {r['completadas']:.0%} "
                  f"(avance {r['avance']:.0%}){'  <- la mejor hasta ahora' if nueva else ''}", flush=True)

    fin_exploracion = episodes * 0.6
    for ep in range(episodes):
        eps = max(0.05, 1 - ep / fin_exploracion); s = env.reset(); done = False; total = 0.0
        frac = max(0.0, (ep - fin_exploracion) / max(1.0, episodes - fin_exploracion))
        alfa = alpha + (alpha_final - alpha) * frac
        while not done:
            a = rng.randrange(NA) if rng.random() < eps else int(np.argmax(Q[s]))
            s2, r, done, ok = env.step(a); total += r
            Q[s, a] += alfa * (r + (0 if done else gamma * Q[s2].max()) - Q[s, a]); s = s2
        exitos.append(ok)
        if al_episodio is not None:
            al_episodio(ep, env, ok, total, eps, Q)
        if progreso and (ep + 1) % max(1, episodes // 10) == 0:
            print(f"  episodio {ep + 1:5d}/{episodes}  exploración {eps:.2f}  aprendizaje {alfa:.3f}  "
                  f"completadas (últimas 200) {sum(exitos) / len(exitos):.0%}", flush=True)
        if validar_cada and ((ep + 1) % validar_cada == 0 or ep + 1 == episodes) and ep >= episodes * 0.3:
            validar(ep + 1)
    if validar_cada and mejor_nota[0] >= 0:
        if progreso:
            print(f"  Se queda la tabla de la pista {mejor_ep} (completó {mejor_nota[0]:.0%} en la prueba).")
        return mejor_Q
    return Q


def evaluate(pol, n=200, seed=999, aleatorio=False, pista=C.TIPO_PISTA, version_estado=VERSION_ESTADO):
    """pol(perc) -> acción. Si pol tiene .avisar(lado) (ConductorConBifurcacion), recibe
    el aviso de la "cámara" en cada bifurcación.
    Devuelve: completadas, avance medio, fracción en reversa, pasos promedio al completar,
    y fracción de bifurcaciones en las que tomó la rama pedida."""
    env = Env(seed, aleatorio, pista=pista, version_estado=version_estado)
    okc = 0; rev = 0; tot = 0; prog = 0; steps_ok = []; bif_ok = 0; bif_n = 0
    for _ in range(n):
        env.reset(); done = False
        if hasattr(pol, "reiniciar"): pol.reiniciar()
        while not done:
            a = pol(env.perc); rev += ACTIONS[a][0] < 0; tot += 1
            _, _, done, ok = env.step(a)
            if env.aviso_bif is not None and hasattr(pol, "avisar"):
                pol.avisar(env.aviso_bif)
        okc += ok; prog += env.idx / len(env.tr)
        if ok: steps_ok.append(env.t)
        for lado, tomada in zip(env.bif_lado, env.bif_tomada):
            if tomada != 0:
                bif_n += 1; bif_ok += lado == tomada
    return dict(completadas=round(okc / n, 3), avance=round(prog / n, 3),
                reversa=round(rev / tot, 3),
                pasos=(round(float(np.mean(steps_ok))) if steps_ok else None),
                rama=(round(bif_ok / bif_n, 3) if bif_n else None))


def pol_q(Q):
    return conductor_tabla(Q)
