"""Simulador REALISTA de la pista real (30/11/2026, noche): lo de simulador.py + lo que tiene la vida real.

Sobre la copia de la pista de la foto (optimizar_pista_real.pista_real) agrega:
  - el ciclo de la Pi tal como corre en pi_conducir.py: al cambiar entre adelante y reversa, primero FRENA
    girando las ruedas (ESPERA_GIRO pasos), después ejecuta la acción decidida (el conductor espera en la pausa);
  - fricción: velocidad que varía en cada paso y llantas que patinan un poco al girar (el carro gira menos);
  - relieves: pequeños golpes que tuercen el rumbo;
  - el carro que SE PEGA a veces al arrancar con las ruedas giradas (hasta que cambia de sentido o frena;
    con el detector de pi_conducir: si está pegado 8 pasos con la cinta a medias, frena 1 paso);
  - brillo de la pista que cambia por zonas (reflejos) y la calibración que no coincide del todo;
  - ruido de los sensores y retardo de las órdenes.
Los rangos se ajustaron para que, con el conductor de la noche del 30/11, salgan las mismas estadísticas que
las corridas reales (reversa ~49 %, ~14 pérdidas y ~8 cruces bruscos de la cinta por 100 pasos siguiéndola).

    py sim_realista.py --calibrar      # compara las estadísticas con las del carro real
"""
import math
import os
import random
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import config_carro as C  # noqa: E402

# rangos de la física y de las imperfecciones (se sortean por corrida)
# (01/12/2026 ~16:30, desktop, calibrar_sim.py) RECALIBRADO con las corridas reales #10, #11 y #12 (sensores arreglados,
# calibración de las 14:51; TAREA_DESKTOP ~16:00). Con el conductor y la V actuales:
#                 reversa   pausa de giro   pérdidas/100 siguiendo   atascos/min
#   real          34,6 %    16,5 %          14,5                     3,9
#   antes (REAL_ANTERIOR) 32,9 %  13,3 %    20,3                     1,29
#   ahora         36.7 %    12.2 %          14.3                     3.78
# Escalas sobre los rangos anteriores: {"vibra": 0.584, "corre": 0.495, "pega": 2.019, "tau": 1.842, "friccion": 2.711, "v": 0.873, "v_rev": 0.942, "golpe": 1.1, "golpe_grande": 1.681, "patina": 0.915}
# (motor con más inercia y que se pega más, más fricción, ~13 % más lento, menos vibración y corrimiento del sensor)
REAL = dict(
    tau=(0.2763, 0.8289),
    sig=(0.005, 0.01),
    der=(0.65, 1.0),
    v=(0.7159, 0.8293),
    v_rev=(0.7724, 0.8949),
    dmax=(0.85, 1.1),
    t_dir=(0.7, 2.0),
    ruido=(0.02, 0.05),
    friccion=(0.0813, 0.2711),
    patina=(0.732, 0.915),
    golpe=(0.165, 0.66),
    golpe_grande=(0.0, 0.0504),
    pega=(0.0, 0.5048),
    brillo_min=(0.55, 1.0),
    calib=(0.75, 1.1),
    retardo=(0, 1),
    vibra=(0.2044, 0.3212),
    corre=(0.0015, 0.0025),
)
REAL_ANTERIOR = dict(
    tau=(0.15, 0.45), sig=(0.005, 0.010), der=(0.65, 1.0), v=(0.82, 0.95), v_rev=(0.82, 0.95),
    dmax=(0.85, 1.10), t_dir=(0.7, 2.0), ruido=(0.02, 0.05),
    friccion=(0.03, 0.10),        # variación de la velocidad en cada paso (fracción)
    patina=(0.80, 1.00),          # cuánto del giro "teórico" hace de verdad (llantas que patinan)
    golpe=(0.15, 0.6),            # desviación del rumbo por paso por los relieves, grados
    golpe_grande=(0.0, 0.03),     # probabilidad por paso de un golpe grande (2-5°)
    pega=(0.0, 0.25),             # probabilidad de pegarse al arrancar con las ruedas giradas
    brillo_min=(0.55, 1.0),       # la cinta se lee con esta fracción en las zonas con reflejo
    calib=(0.75, 1.10),           # desajuste general de la calibración del negro
    retardo=(0, 1),
    # calibrado con las corridas reales del 30/11 (21:33-22:15): con esto salen ~15 pérdidas y ~7 cruces bruscos
    # de la cinta por 100 pasos siguiéndola (real: 14,1 y 8,0). Las lecturas reales saltan ±0,3 de un paso al otro.
    vibra=(0.35, 0.55),           # vibración: la lectura de cada sensor se multiplica por (1 ± esto) en cada paso
    corre=(0.003, 0.005),         # vibración lateral del sensor, m (se suma a su posición en cada paso)
)
ESPERA_GIRO = 3
FRENO = 0.6      # fracción de la velocidad que queda en cada paso de freno (01/12: calibrar con las reversas reales)
ANTICIPO_V = None  # m: distancia sensores de cinta -> V cuando se ve el amarillo (pista real ~0,26; None = la de config)
PAUSA_SOLO_LADO = False  # (01/12 ~16:20, prueba) True: la pausa de giro solo si las ruedas cambian de lado al cambiar de sentido
GIRO_AVISO = None     # (01/12 ~18:00) (min, max) grados: al avisar la V, torcer el carro este ángulo (sorteado por semilla;
                      # + = a la izquierda) girando alrededor de los sensores, como si llegara inclinado de la esquina
CORRIDO_AVISO = None  # (min, max) m: y correrlo de lado (+ = a la izquierda). None = como antes
PARAR_AVISO = False  # True: el carro se detiene al ver el amarillo (como la Pi, que pregunta la rama)
LARGA = 31       # una reversa de más de estos pasos cuenta como 'larga'
BIF_PARAMS = {}  # cambios a la maniobra de la V (bifurcacion_decidida.PARAMETROS)
ANTICIPO = None  # (min, max) m: dónde avisa la V (en la pista real el amarillo deja los sensores ~26 cm antes)


def _sortear(rng, rangos=REAL):
    f = {}
    for k, (a, b) in rangos.items():
        f[k] = rng.randint(a, b) if isinstance(a, int) and isinstance(b, int) else rng.uniform(a, b)
    return f


def correr(params, semilla, rangos=REAL, espera_giro=ESPERA_GIRO, stats=False, verde=None):
    """verde = (paso, fábrica): en ese paso empieza la acción retroceder del verde con el objeto que da fábrica()
    (interfaz de pi_conducir.RetrocesoVerde: paso(perc, n, tiempo_acabado) -> (accion, lenta, extra) o None)."""
    import simulador
    import conductor_predictivo as CP
    import optimizar_pista_real as O
    from bifurcacion_decidida import ConductorBifurcacionDecidida
    from comun import ACTIONS
    rng = random.Random(semilla * 7 + 3)
    f = _sortear(rng, rangos)
    C.OFF_MAX = O.OFF_MAX_REAL
    env = simulador.Env(semilla, aleatorio=False)
    if ANTICIPO is not None:
        C.BIF_ANTICIPO = random.Random(semilla * 17 + 9).uniform(*ANTICIPO)
    if ANTICIPO_V is not None:
        C.BIF_ANTICIPO = ANTICIPO_V
    env.reset(pista=O.pista_real(random.Random(semilla * 13 + 5)))
    v_ad = C.V * f["v"]; v_at = C.V_REVERSA * f["v_rev"]
    dmax = math.radians(C.DMAX_GRADOS) * f["dmax"]; dmax_der = dmax * f["der"]
    env.sig = f["sig"]; env.ruido = f["ruido"]
    t_tope = C.T_DIRECCION_TOPE * f["t_dir"]; t_centro = C.T_DIRECCION_CENTRO * f["t_dir"]
    tau = f["tau"]; L = C.L
    # brillo por zonas: suma de dos ondas a lo largo de la pista
    fases = [rng.uniform(0, 6.28) for _ in range(2)]; largos = [rng.uniform(0.3, 1.2) for _ in range(2)]
    def brillo(idx):
        s = idx * C.DS
        w = 0.5 + 0.25 * math.sin(6.28 * s / largos[0] + fases[0]) + 0.25 * math.sin(6.28 * s / largos[1] + fases[1])
        return f["calib"] * (1 - (1 - f["brillo_min"]) * w)
    def leer():
        if f["corre"] > 0:                          # el sensor se mueve de lado con la vibración
            dy = rng.gauss(0, f["corre"]); x0, y0 = env.x, env.y
            env.x -= dy * math.sin(env.th); env.y += dy * math.cos(env.th)
            l, r = env._sense(); env.x, env.y = x0, y0
        else:
            l, r = env._sense()
        b = brillo(env.idx)
        return tuple(min(1.0, max(0.0, x * b * (1 + rng.gauss(0, f["vibra"])) + rng.gauss(0, 0.01))) for x in (l, r))
    l, r = leer(); env.perc.reiniciar(l, r)
    pol = ConductorBifurcacionDecidida(CP.ConductorPredictivo(**params, razon_ciego=C.V / C.V_REVERSA), **BIF_PARAMS)
    pol.reiniciar()
    cola = [(1, 0)] * f["retardo"]
    retro = None; t_fin = 0; lenta = False; v_info = dict(verde_off_max=0.0, verde_fin_perdida=None, verde_atras=0,
                                                         verde_salio=False, verde_activa=False)
    # (01/12, desktop v14) verde: historial de las órdenes EJECUTADAS (sin pausas de giro) para retroceder por el camino
    # (retroceso_camino.RetrocesoCamino) y medidas de la continuidad de la reversa. Con verde=None no se usa.
    hist_verde = [] if verde is not None else None; verde_hecho = False; v_seg = 0
    if verde is not None:
        v_info.update(verde_t0=-1, verde_pasos=0, verde_seguidas_max=0, verde_adelante=0, verde_tramos=0,
                      verde_fin_off=0.0)
    pre = 0; pendiente = False; d_ant = 0; g_ant = 0; a = ACTIONS.index((1, 0))
    v_real = 0.0; delta = 0.0; pegado = False; n_pegado = 0; d_cmd_ant = 0
    done = ok = False; t = 0; rev = 0; seguidas = 0; largas = 0; atascos = 0; eps = []
    ref_idx, ref_t = env.idx, 0
    perdidas = 0; seguir = 0; cruces = 0; e_prev = None; vis_prev = True
    llegada = [(-1, 0, 0, 0)] * len(env.tr.bifs)   # estado al avisar cada V (ver _llegada); -1 = no llegó
    th_tronco = [_rumbo_tronco(env.tr, i0) for i0, _, _ in env.tr.bifs]
    giro_av, corrido_av = _torcedura(semilla)
    # (01/12 ~16:40, desktop) métricas DENTRO de la maniobra de la V (desde el aviso hasta que termina), para separar lo
    # que pasa en la V de la conducción normal. Solo miden: no cambian la vuelta.
    pasos_man = rev_man = n_rev_man = rev16_man = atascos_man = 0; ini_man = False
    pasos_pausa = 0                                 # (01/12 ~16:10) pasos en la pausa de giro: solo mide
    while not done:
        man = pol.activo                            # este paso lo decide la maniobra de la V
        # verde[0]: el paso en que empieza, o una función (t, perc) -> True para empezar ahí (p. ej. recién perdida)
        if verde is not None and not verde_hecho and (verde[0](t, env.perc) if callable(verde[0]) else t == verde[0]):
            verde_hecho = True; fab = verde[1]
            retro = fab(hist_verde[-120:]) if getattr(fab, "USA_HISTORIAL", False) else fab()
            t_fin = t + int(3.0 / C.DT); v_info["verde_activa"] = True; v_info["verde_t0"] = t
        if not pre and not pendiente:
            if retro is not None:
                rr = retro.paso(env.perc, t, tiempo_acabado=t >= t_fin)
                if rr is None:
                    if hasattr(retro, "al_terminar"):  # (v14) p. ej. RetrocesoCamino reinicia el conductor
                        retro.al_terminar(pol, env.perc)
                    retro = None; lenta = False; v_info["verde_fin_perdida"] = env.perc.is_lost
                    if hist_verde is not None:
                        v_info["verde_fin_off"] = env.off
                    a = pol(env.perc)
                else:
                    a, lenta, extra = rr; t_fin += extra
            else:
                a = pol(env.perc)
        d_n, g_n = ACTIONS[a]
        if (not pre and not pendiente and espera_giro and d_ant != 0 and d_n != d_ant
                and (not PAUSA_SOLO_LADO or g_n != g_ant)):
            pre = espera_giro
        if pre:
            cmd = (0, g_n); pre -= 1; g_ant = g_n; pasos_pausa += 1   # pausa de giro ("girando-quieto" en la Pi)
            if not pre:
                pendiente = True
        else:
            cmd = (d_n, g_n); d_ant, g_ant = d_n, g_n; pendiente = False
            if hist_verde is not None and d_n != 0:
                hist_verde.append((d_n, g_n, bool(lenta and retro is not None)))
        if hist_verde is not None and retro is not None:   # continuidad de la reversa del verde (órdenes)
            v_info["verde_pasos"] += 1
            if cmd[0] < 0:
                v_seg += 1; v_info["verde_seguidas_max"] = max(v_info["verde_seguidas_max"], v_seg)
                v_info["verde_tramos"] += v_seg == 1
            elif cmd[0] > 0:
                v_seg = 0; v_info["verde_adelante"] += 1
        cola.append(cmd); d, g = cola.pop(0)
        # dirección
        objetivo = g * (dmax if g >= 0 else dmax_der)
        vel = dmax / (t_tope if g != 0 else t_centro)
        delta += max(-vel * C.DT, min(vel * C.DT, objetivo - delta))
        # tracción: impulso al cambiar de sentido; pegarse al arrancar con las ruedas giradas
        if d != d_cmd_ant:
            pegado = False; n_pegado = 0
            if d != 0 and abs(v_real) < 0.03 and g != 0 and rng.random() < f["pega"]:
                pegado = True
        d_cmd_ant = d
        if pegado:
            n_pegado += 1
            if n_pegado >= 8:                       # el detector de pi_conducir: frenar 1 paso
                pegado = False; n_pegado = 0; d_cmd_ant = 0
        v_ped = 0.0 if (d == 0 or pegado) else d * (v_ad if d > 0 else v_at * (0.8 if lenta and retro is not None else 1.0)) * (1 + rng.gauss(0, f["friccion"]))
        if retro is not None:
            v_info["verde_off_max"] = max(v_info["verde_off_max"], env.off); v_info["verde_atras"] += d < 0
            v_info["verde_salio"] |= env.off > C.OFF_MAX
        v_real += (v_ped - v_real) * (1 - math.exp(-C.DT / tau))
        if d == 0:
            v_real *= FRENO                         # el freno corto del TB6612 (en el carro real sigue rodando un poco)
        env.x += v_real * math.cos(env.th) * C.DT; env.y += v_real * math.sin(env.th) * C.DT
        golpe = rng.gauss(0, f["golpe"])
        if rng.random() < f["golpe_grande"]:
            golpe += rng.choice([-1, 1]) * rng.uniform(2, 5)
        env.th += v_real / L * math.tan(delta) * C.DT * f["patina"] + math.radians(golpe) * min(1.0, abs(v_real) / 0.3)
        l, r = leer()
        if not pre and not pendiente:
            env.perc.actualizar(l, r, a)
        t += 1
        # bifurcaciones (como Env.step)
        env.aviso_bif = None
        for k, (i0, im, i1) in enumerate(env.tr.bifs):
            if not env.bif_avisada[k] and env.idx >= env.bif_aviso_idx[k]:
                env.bif_avisada[k] = True; env.aviso_bif = env.bif_lado[k]
                llegada[k] = _llegada(env.perc, env.rama, env.idx - i0); k_av = k
            if env.bif_tomada[k] == 0 and env.idx >= im:
                env.bif_tomada[k] = env.rama
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif)
            if PARAR_AVISO:
                v_real = 0.0                        # la Pi frena al contar el amarillo y pregunta la rama
            if giro_av is not None:
                _torcer(env, giro_av, corrido_av)
            llegada[k_av] = llegada[k_av][:3] + (_angulo_decimas(env.th - th_tronco[k_av]),)
        # métricas
        atras = d < 0
        rev += atras
        pasos_man += man; rev_man += atras and man
        if seguidas and not atras:
            eps.append(seguidas)
            if ini_man:                             # la reversa empezó dentro de la maniobra
                n_rev_man += 1; rev16_man += seguidas >= 16
        if atras and not seguidas:
            ini_man = man
        seguidas = seguidas + 1 if atras else 0
        largas += seguidas == LARGA
        if (env.idx - ref_idx) * C.DS >= 0.05:
            ref_idx, ref_t = env.idx, t
        elif t - ref_t >= 60:
            atascos += 1; atascos_man += man; ref_idx, ref_t = env.idx, t
        vis = not env.perc.is_lost
        if d > 0 and vis:
            seguir += 1
        if vis_prev and not vis:
            perdidas += 1
        if vis and e_prev is not None and abs(e_prev) > 0.25 and abs(env.perc.e) > 0.25 and e_prev * env.perc.e < 0:
            cruces += 1
        e_prev = env.perc.e if vis else None; vis_prev = vis
        env.lost = 0 if vis else env.lost + 1
        if env.idx >= len(env.tr) - 5:
            done = ok = True
        elif env.off > C.OFF_MAX or env.lost > C.LOST_MAX or t >= C.PASOS_MAX:
            done = True
    rama = [tk == lb for lb, tk in zip(env.bif_lado, env.bif_tomada) if tk != 0]
    res = dict(pasos_pausa=pasos_pausa, llegada=llegada, pasos_man=pasos_man, rev_man=rev_man, n_rev_man=n_rev_man, rev16_man=rev16_man,
               atascos_man=atascos_man, ok=ok, avance=env.idx / len(env.tr), pasos=t, frev=rev / max(1, t), largas=largas, atascos=atascos,
               perdidas=perdidas, seguir=seguir, cruces=cruces, rama=sum(rama), n_bif=len(env.bif_lado), bif=list(zip(env.bif_lado, env.bif_tomada)),
               n_rev=len(eps), pasos_rev=sum(eps), rev16=sum(x >= 16 for x in eps), rev_cm=sum(eps) * C.DT * v_at * 100,
               **v_info)
    return res


def _rumbo_tronco(tr, i0):
    """Rumbo (rad) del tronco recto justo antes de la división i0."""
    (x1, y1), (x2, y2) = tr.pts[i0 - 2], tr.pts[i0 - 1]
    return math.atan2(float(y2 - y1), float(x2 - x1))


def _torcedura(semilla):
    """(giro en grados, corrido en m) de GIRO_AVISO / CORRIDO_AVISO para esta semilla, o (None, None)."""
    if GIRO_AVISO is None and CORRIDO_AVISO is None:
        return None, None
    r = random.Random(semilla * 31 + 7)
    g = r.uniform(*GIRO_AVISO) if GIRO_AVISO is not None else 0.0
    c = r.uniform(*CORRIDO_AVISO) if CORRIDO_AVISO is not None else 0.0
    return g, c


def _torcer(env, giro, corrido):
    """Gira el carro `giro` grados alrededor del punto de los sensores y lo corre `corrido` m de lado (+ = izquierda)."""
    sx = env.x + C.SX * math.cos(env.th); sy = env.y + C.SX * math.sin(env.th)
    th = env.th + math.radians(giro)
    sx -= corrido * math.sin(th); sy += corrido * math.cos(th)
    env.x = sx - C.SX * math.cos(th); env.y = sy - C.SX * math.sin(th); env.th = th


def _angulo_decimas(d):
    """Ángulo (rad) normalizado a (-180°, 180°], en décimas de grado enteras (+ = a la izquierda del tronco)."""
    while d > math.pi:
        d -= 2.0 * math.pi
    while d <= -math.pi:
        d += 2.0 * math.pi
    return int(math.floor(math.degrees(d) * 10 + 0.5))


def _llegada(perc, rama, pasos):
    """(01/12, TAREA_DESKTOP 16:10) cómo llegó el carro a la V al contar el amarillo: (estado, rama, pasos) con
    estado 0 = perdido (en el hueco de la V), 1 = un sensor sobre la cinta, 2 = los dos sobre la cinta (p. ej. montado en
    un tramo inclinado); rama = la más cercana a los sensores (1 izq, -1 der; antes de la V siempre 1); pasos = cuánto
    pasó la división, en puntos de la pista (x DS m). Solo para medir: no cambia la vuelta."""
    estado = 0 if perc.is_lost else (2 if perc.l >= 0.5 and perc.r >= 0.5 else 1)
    return (estado, rama, pasos)


def resumen(res):
    n = len(res); okn = sum(r["ok"] for r in res)
    seg = sum(r["seguir"] for r in res)
    return dict(completa=okn / n, avance=sum(r["avance"] for r in res) / n,
                pasos=sum(r["pasos"] for r in res if r["ok"]) / max(1, okn),
                reversa=sum(r["pasos"] * r["frev"] for r in res) / max(1, sum(r["pasos"] for r in res)),
                largas=sum(r["largas"] for r in res) / n, atascos=sum(r["atascos"] for r in res) / n,
                perdidas_100=100 * sum(r["perdidas"] for r in res) / max(1, seg),
                cruces_100=100 * sum(r["cruces"] for r in res) / max(1, seg),
                rama=sum(r["rama"] for r in res) / max(1, sum(r["n_bif"] for r in res)),
                rev_media=sum(r["pasos_rev"] for r in res) / max(1, sum(r["n_rev"] for r in res)),
                rev_tope=sum(r["rev16"] for r in res) / max(1, sum(r["n_rev"] for r in res)),
                rev_cm_vuelta=sum(r["rev_cm"] for r in res) / n)


def puntaje(res):
    s = 0.0
    for r in res:
        base = (1 + 0.5 * max(0.0, 1 - r["pasos"] / 1800) - 0.8 * r["frev"]) if r["ok"] else 0.5 * r["avance"]
        cr = r["cruces"] / max(1, r["seguir"])
        s += base - 0.08 * min(r["largas"], 5) - 0.15 * min(r["atascos"], 5) - 1.0 * cr
    return s / len(res)


def _uno(args):
    params, s, rangos = args
    return correr(params, s, rangos)


def evaluar(params, semillas, rangos=REAL, pool=None):
    jobs = [(params, s, rangos) for s in semillas]
    res = pool.map(_uno, jobs) if pool else [_uno(j) for j in jobs]
    out = resumen(res); out["puntaje"] = puntaje(res)
    return out


def conductor_actual():
    import conductor_predictivo as CP
    import optimizar_pista_real as O
    c = CP.crear("predictivo", busqueda=C.BUSQUEDA_PI, inercia=0)
    return {k: getattr(c, k) for k in list(O.ESPACIO) + ["lado_ultimo"]}


if __name__ == "__main__":
    from multiprocessing import Pool
    if "--calibrar" in sys.argv:
        with Pool(os.cpu_count()) as p:
            r = evaluar(conductor_actual(), list(range(500, 700)), pool=p)
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})
        print("real (corridas 21:33-22:15): reversa 0.49, perdidas_100 14.1, cruces_100 8.0")
