"""sim_realista.correr en la TARJETA GRÁFICA (CUDA, con CuPy): miles de vueltas a la vez.

Cada vuelta es un hilo de la GPU que ejecuta sim_gpu_kernel.cu, una traducción línea por línea de
sim_realista.correr + el conductor predictivo + la maniobra de la V. La pista, la física sorteada y el estado del
generador de números aleatorios de cada semilla se preparan en Python con el MISMO código del simulador, así la
vuelta en la GPU usa los mismos números aleatorios que en el procesador.

    py -3.13 sim_gpu.py --verificar          # compara GPU vs procesador vuelta por vuelta (unos minutos)
    py -3.13 sim_gpu.py --velocidad          # cuántas vueltas por segundo da la GPU

Uso desde Python (mismo resultado que entrenar_todo.evaluar para cada candidato):
    import sim_gpu
    resultados = sim_gpu.evaluar(lista_de_params, semillas, rangos)

Si cambias sim_realista.py, simulador.Env._sense, comun.Percepcion, conductor_predictivo.py o
bifurcacion_decidida.py, hay que cambiar sim_gpu_kernel.cu igual y volver a correr --verificar.
"""
import argparse
import inspect
import math
import os
import random
import sys
import time
import warnings

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import bifurcacion_decidida as BD  # noqa: E402
import comun  # noqa: E402
import conductor_predictivo as CP  # noqa: E402
import config_carro as C  # noqa: E402
import optimizar_pista_real as O  # noqa: E402
import sim_realista as S  # noqa: E402

# mismo orden que el enum P_* de sim_gpu_kernel.cu
PARAMS = ["u_e", "kd", "umbral", "pasos_agudo", "pasos_tope", "busqueda", "hueco", "seguir_min", "extra_reversa",
          "extra_prop", "margen_reversa", "max_reversa", "salir_otro", "max_girar", "voltear", "min_reversa",
          "min_girar", "razon_ciego", "salir_girar", "prep", "prep_max", "escalar", "rev_fuerte", "girar_fuerte",
          "lado_visto", "atras_recto", "otro_e", "lado_e", "girar_visto", "lado_cruce", "pulso_e", "pulso_n",
          "contra_de", "inercia", "inercia_ad", "ver_min", "pico_min", "escalar_crece", "lado_ultimo",
          "ciclo_seguir", "deriv_reset"]
# maniobra de la V (bifurcacion_decidida.PARAMETROS), mismo orden que el enum B_* del kernel. En los candidatos
# van con el prefijo "bif_" (p. ej. "bif_reversa"); los que falten usan PARAMETROS.
BIF_PARAMS = ["buscar_atras", "reversa", "giro_reversa", "avance_min", "avance", "cortar", "ventana", "busca",
              "busca_atras", "memoria", "umbral", "comprometido", "atras_recto", "acercar_cm", "volver", "volver_extra",
              "entrar", "entrar_der", "atras_extra", "atras_extra_der", "acercar_der", "buscar_atras_der", "reversa_der",
              "avance_der", "atras_tronco", "atras_tronco_der", "atras_tronco_dos",
              "reversa_max_cm", "ventana_ad", "busca_fin", "borde_min", "post_bloqueo",
              "rev_presupuesto", "post_avance", "post_forzar"]
assert set(BIF_PARAMS) == set(BD.PARAMETROS), set(BIF_PARAMS) ^ set(BD.PARAMETROS)
MAXB = 4                     # bifurcaciones máximas por pista
NSI = 9 + 4 * MAXB           # enteros por semilla (enum SI_*)
NSF = 33 + MAXB              # reales por semilla (enum SF_*)
NOUT = 32 + 5 * MAXB         # resultados por vuelta (enum O_*; los 12 últimos: el verde)
O_VERDE = 20 + 5 * MAXB
MT_N = 624
ESPERA_GIRO_DEF = 2          # como entrenar_todo._correr: p.pop("espera_giro", 2)

# `deshacer` (repetir al revés los pasos en la reversa) no está en el kernel: debe ser 0 (TAREA_DESKTOP: apagado)
_DEFAULTS = {k: v.default for k, v in inspect.signature(CP.ConductorPredictivo.__init__).parameters.items()
             if k not in ("self", "nombre", "deshacer")}
_BIF_ANTICIPO_DEF = C.BIF_ANTICIPO
assert set(_DEFAULTS) == set(PARAMS), set(_DEFAULTS) ^ set(PARAMS)


def disponible():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import cupy as cp
            return cp.cuda.runtime.getDeviceCount() > 0
    except Exception:
        return False


def _cp():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import cupy as cp
    return cp


# ---------------------------------------------------------------- parámetros del conductor
def separar(params):
    """params -> (params del conductor, espera_giro, cambios a la maniobra de la V)."""
    p = dict(params)
    eg = int(p.pop("espera_giro", ESPERA_GIRO_DEF))
    bif = {k[4:]: p.pop(k) for k in list(p) if k.startswith("bif_")}
    return p, eg, bif


def vector(params):
    """params (como en entrenar_todo) -> (vector de NPAR reales, espera_giro, vector de la V). Igual que
    ConductorPredictivo(**params, razon_ciego=C.V / C.V_REVERSA) envuelto en ConductorBifurcacionDecidida."""
    p, eg, bif = separar(params)
    if p.pop("deshacer", 0):
        raise ValueError("deshacer = 1 no está en el kernel de la GPU")
    if set(bif) - set(BIF_PARAMS):
        raise TypeError(f"parámetros desconocidos de la V: {set(bif) - set(BIF_PARAMS)}")
    bp = dict(BD.PARAMETROS); bp.update({k: v for k, v in bif.items() if v is not None})
    desconocidos = set(p) - set(PARAMS)
    if desconocidos:
        raise TypeError(f"parámetros desconocidos para ConductorPredictivo: {desconocidos}")
    full = dict(_DEFAULTS); full.update(p); full["razon_ciego"] = C.V / C.V_REVERSA
    if full["lado_e"] is None:
        full["lado_e"] = full["u_e"]
    full["pulso_n"] = max(1, int(full["pulso_n"]))
    return [float(full[k]) for k in PARAMS], eg, [float(bp[k]) for k in BIF_PARAMS]


# ---------------------------------------------------------------- semillas (en el procesador)
def preparar(semilla, rangos):
    """Hace lo mismo que sim_realista.correr hasta justo antes del bucle y devuelve el estado."""
    import simulador
    rng = random.Random(semilla * 7 + 3)
    f = S._sortear(rng, rangos)
    C.OFF_MAX = O.OFF_MAX_REAL
    env = simulador.Env(semilla, aleatorio=False)
    C.BIF_ANTICIPO = _BIF_ANTICIPO_DEF          # como en un proceso nuevo (correr cambia este global y no lo devuelve)
    if S.ANTICIPO is not None:
        C.BIF_ANTICIPO = random.Random(semilla * 17 + 9).uniform(*S.ANTICIPO)
    if S.ANTICIPO_V is not None:
        C.BIF_ANTICIPO = S.ANTICIPO_V
    env.reset(pista=O.pista_real(random.Random(semilla * 13 + 5)))
    v_ad = C.V * f["v"]; v_at = C.V_REVERSA * f["v_rev"]
    dmax = math.radians(C.DMAX_GRADOS) * f["dmax"]; dmax_der = dmax * f["der"]
    env.sig = f["sig"]; env.ruido = f["ruido"]
    t_tope = C.T_DIRECCION_TOPE * f["t_dir"]; t_centro = C.T_DIRECCION_CENTRO * f["t_dir"]
    fases = [rng.uniform(0, 6.28) for _ in range(2)]; largos = [rng.uniform(0.3, 1.2) for _ in range(2)]

    def brillo(idx):
        s = idx * C.DS
        w = 0.5 + 0.25 * math.sin(6.28 * s / largos[0] + fases[0]) + 0.25 * math.sin(6.28 * s / largos[1] + fases[1])
        return f["calib"] * (1 - (1 - f["brillo_min"]) * w)

    def leer():
        assert f["corre"] > 0
        dy = rng.gauss(0, f["corre"]); x0, y0 = env.x, env.y
        env.x -= dy * math.sin(env.th); env.y += dy * math.cos(env.th)
        l, r = env._sense(); env.x, env.y = x0, y0
        b = brillo(env.idx)
        return tuple(min(1.0, max(0.0, x * b * (1 + rng.gauss(0, f["vibra"])) + rng.gauss(0, 0.01))) for x in (l, r))

    l, r = leer(); env.perc.reiniciar(l, r)
    assert f["retardo"] in (0, 1) and len(env.tr.bifs) <= MAXB
    pc = env.perc
    si = [0, len(env.tr), f["retardo"], env.idx, len(env.tr.bifs), pc.side, pc.last_a, pc.n_lost, int(pc.is_lost)]
    ims = [im for _, im, _ in env.tr.bifs]
    pad = lambda xs: list(xs) + [0] * (MAXB - len(xs))
    si += pad(ims) + pad(env.bif_lado) + pad(env.bif_aviso_idx) + pad([i0 for i0, _, _ in env.tr.bifs])
    sf = [v_ad, v_at, dmax, dmax_der, t_tope, t_centro, f["tau"], f["patina"], f["golpe"], f["golpe_grande"],
          f["pega"], f["friccion"], f["vibra"], f["corre"], f["calib"], f["brillo_min"], f["sig"], f["ruido"],
          fases[0], fases[1], largos[0], largos[1], env.x, env.y, env.th, env.off, pc.l, pc.r, pc.e, pc.e_prev]
    giro, corrido = S._torcedura(semilla)              # llegada inclinada a la V (GIRO_AVISO / CORRIDO_AVISO)
    sf += [giro or 0.0, corrido or 0.0, 0.0 if giro is None else 1.0]
    sf += pad([S._rumbo_tronco(env.tr, i0) for i0, _, _ in env.tr.bifs])
    estados = []
    for g in (rng, env.rng):
        _, st, gn = g.getstate()
        estados.append((list(st), gn))
    return dict(si=si, sf=sf, pts=np.asarray(env.tr.pts, float), alt=np.asarray(env.tr.alt, float),
                en_bif=np.asarray(env.tr.en_bif, np.uint8), estados=estados, v_at=v_at)


def _config_sim():
    return dict(FRENO=S.FRENO, ANTICIPO=S.ANTICIPO, ANTICIPO_V=S.ANTICIPO_V, PARAR_AVISO=S.PARAR_AVISO,
                PAUSA_SOLO_LADO=S.PAUSA_SOLO_LADO, GIRO_AVISO=S.GIRO_AVISO, CORRIDO_AVISO=S.CORRIDO_AVISO)


def _poner_config(cfg):
    for k, v in cfg.items():
        setattr(S, k, v)


def _preparar_job(args):
    _poner_config(args[2])
    return preparar(args[0], args[1])


_cache = {}


def _semillas(semillas, rangos, pool=None):
    clave_r = (tuple(sorted(rangos.items())), S.ANTICIPO, S.ANTICIPO_V, S.GIRO_AVISO, S.CORRIDO_AVISO)
    faltan = [s for s in semillas if (s, clave_r) not in _cache]
    if faltan and len(_cache) + len(faltan) > 20000:
        _cache.clear()                           # vaciar ANTES de cargar (antes se vaciaba después y faltaban)
        faltan = list(semillas)
    if faltan:
        jobs = [(s, rangos, _config_sim()) for s in faltan]
        res = pool.map(_preparar_job, jobs, chunksize=8) if pool and len(faltan) > 16 else map(_preparar_job, jobs)
        for s, d in zip(faltan, res):
            _cache[(s, clave_r)] = d
    return [_cache[(s, clave_r)] for s in semillas]


# ---------------------------------------------------------------- el kernel
_kernels = {}


def _kernel(verde=False):
    import pi_conducir as P
    defs = dict(
        VERDE_MODO=int(bool(verde)), T_VERDE=int(3.0 / C.DT), RAZON_VERDE=C.V_REVERSA / C.V,
        VOLVER_EXTRA=P.VOLVER_EXTRA, VOLVER_INTENTOS=P.VOLVER_INTENTOS, RETRO_EXTRA_MAX=P.RETRO_EXTRA_MAX,
        RETRO_PERDIDA=P.RETRO_PERDIDA,
        UMBRAL_PERDIDA=comun.UMBRAL_PERDIDA, UMBRAL_LADO=comun.UMBRAL_LADO, SX=C.SX, SY=C.SY, SY2=C.SY ** 2,
        MEDIO_ANCHO=C.ANCHO_LINEA / 2, DT=C.DT, DS=C.DS, LARGO_EJES=C.L, FRENO=S.FRENO, OFF_MAX=O.OFF_MAX_REAL,
        LOST_MAX=C.LOST_MAX, PASOS_MAX=C.PASOS_MAX, LARGA=S.LARGA, DEG2RAD=math.pi / 180.0, MAXB=MAXB,
        PI_=math.pi, RAD2DEG=180.0 / math.pi, PARAR_AVISO=int(bool(S.PARAR_AVISO)), PAUSA_SOLO_LADO=int(bool(S.PAUSA_SOLO_LADO)), M_ADELANTE=BD.M_ADELANTE, M_ATRAS=BD.M_ATRAS,
        RAZON_V3=BD.M_ATRAS / BD.M_ADELANTE, INV_RAZON_V3=1.0 / (BD.M_ATRAS / BD.M_ADELANTE))
    cab = "".join(f"#define {k} ({v!r})\n" for k, v in defs.items())
    if cab not in _kernels:
        cp = _cp()
        src = cab + open(os.path.join(AQUI, "sim_gpu_kernel.cu"), encoding="utf-8").read()
        # --fmad=false: sin multiplicación-suma fusionada, para redondear igual que Python
        _kernels[cab] = cp.RawKernel(src, "correr_vueltas", options=("--fmad=false", "-std=c++14"))
    return _kernels[cab]


class _Subidas:
    """Arreglos de las semillas en la GPU."""

    def __init__(self, datos):
        cp = _cp()
        off = 0; si = []; mt = []; gn = []; hg = []
        for d in datos:
            s = list(d["si"]); s[0] = off; off += s[1]; si += s
            for st, g in d["estados"]:
                mt += st; gn.append(0.0 if g is None else g); hg.append(0 if g is None else 1)
        self.si = cp.asarray(np.array(si, np.int32))
        self.sf = cp.asarray(np.array([d["sf"] for d in datos], np.float64).ravel())
        self.mt = cp.asarray(np.array(mt, np.uint32))
        self.gn = cp.asarray(np.array(gn, np.float64)); self.hg = cp.asarray(np.array(hg, np.int32))
        self.pts = cp.asarray(np.concatenate([d["pts"] for d in datos]).ravel())
        self.alt = cp.asarray(np.concatenate([d["alt"] for d in datos]).ravel())
        self.en_bif = cp.asarray(np.concatenate([d["en_bif"] for d in datos]))


_tanda = [8192]   # vueltas por lanzamiento (se ajusta sola para que cada uno dure ~0,4 s)


def correr_crudo(cands, semillas, rangos=S.REAL, pool=None, progreso=None, verde=None):
    """Devuelve (salida [n_cands, n_semillas, NOUT] int32, datos de las semillas).
    verde: None, o el paso en que empieza el verde en cada semilla (lista; -1 = sin verde), con la acción de siempre
    (pi_conducir.RetrocesoVerde), como sim_realista.correr(..., verde=(paso, P.RetrocesoVerde))."""
    cp = _cp()
    datos = _semillas(semillas, rangos, pool)
    sub = _Subidas(datos)
    vecs = [vector(c) for c in cands]
    params = cp.asarray(np.array([v for v, _, _ in vecs], np.float64).ravel())
    espera = cp.asarray(np.array([e for _, e, _ in vecs], np.int32))
    bparams = cp.asarray(np.array([b for _, _, b in vecs], np.float64).ravel())
    k = _kernel(verde is not None)
    vt = cp.asarray(np.array(verde if verde is not None else [-1] * len(semillas), np.int32))
    total = len(cands) * len(semillas)
    salida = np.empty((total, NOUT), np.int32)
    base = 0; hilos = 128
    while base < total:
        n = min(_tanda[0], total - base)
        out = cp.empty(n * NOUT, np.int32)
        t0 = time.perf_counter()
        k(((n + hilos - 1) // hilos,), (hilos,),
          (np.int32(n), np.int32(len(semillas)), np.int32(base), params, espera, bparams, vt, sub.si, sub.sf, sub.mt, sub.gn,
           sub.hg, sub.pts, sub.alt, sub.en_bif, out))
        salida[base:base + n] = cp.asnumpy(out).reshape(n, NOUT)
        dt = time.perf_counter() - t0
        base += n
        if n == _tanda[0]:
            _tanda[0] = int(min(262144, max(1024, n * min(2.0, 0.4 / max(dt, 1e-3)))))
        if progreso:
            progreso(base, total)
    return salida.reshape(len(cands), len(semillas), NOUT), datos


def a_dicts(fila, datos):
    """Resultados de las vueltas de un candidato -> lista de dicts como los de sim_realista.correr."""
    res = []
    for o, d in zip(fila, datos):
        ok, idx, t, rev, largas, atascos, perdidas, seguir, cruces, rama, n_rev, pasos_rev, rev16, desborde = (
            int(x) for x in o[:14])
        if desborde:
            raise RuntimeError("la maniobra de la V no cupo en el kernel (CAMINO_MAX/PLAN_MAX)")
        nb = d["si"][4]
        lados = d["si"][9 + MAXB:9 + MAXB + nb]
        res.append(dict(ok=bool(ok), avance=idx / d["si"][1], pasos=t, frev=rev / max(1, t), largas=largas,
                        atascos=atascos, perdidas=perdidas, seguir=seguir, cruces=cruces, rama=rama,
                        n_bif=nb, bif=list(zip(lados, (int(x) for x in o[14:14 + nb]))),
                        llegada=[tuple(int(x) for x in o[14 + MAXB + 4 * k:14 + MAXB + 4 * k + 4]) for k in range(nb)],
                        **dict(zip(("pasos_man", "rev_man", "n_rev_man", "rev16_man", "atascos_man", "pasos_pausa"),
                                   (int(x) for x in o[14 + 5 * MAXB:20 + 5 * MAXB]))),
                        n_rev=n_rev, pasos_rev=pasos_rev, rev16=rev16,
                        rev_cm=pasos_rev * C.DT * d["v_at"] * 100))
        v = [int(x) for x in o[O_VERDE:O_VERDE + 12]]
        if v[11]:
            raise RuntimeError("el verde no cupo en el kernel (RV_MAX)")
        res[-1].update(verde_activa=bool(v[0]), verde_off_max=v[9] / 1e6, verde_atras=v[6], verde_salio=bool(v[7]),
                       verde_fin_perdida=None if v[8] < 0 else bool(v[8]))
        res[-1].update(verde_t0=v[1], verde_pasos=v[2], verde_seguidas_max=v[3], verde_adelante=v[4],
                       verde_tramos=v[5], verde_fin_off=v[10] / 1e6)
    return res


def evaluar(cands, semillas, rangos=S.REAL, pool=None, progreso=None, puntaje=None, resumir=None):
    """Lo mismo que [entrenar_todo.evaluar((c, semillas, duro)) for c in cands], en la GPU.
    puntaje(res) -> número (por defecto sim_realista.puntaje); resumir(res) -> dict (sim_realista.resumen)."""
    puntaje = puntaje or S.puntaje
    resumir = resumir or S.resumen
    salida, datos = correr_crudo(cands, semillas, rangos, pool, progreso)
    outs = []
    for c, fila in zip(cands, salida):
        res = a_dicts(fila, datos)
        out = resumir(res); out["puntaje"] = round(puntaje(res), 4); out["params"] = c
        outs.append(out)
    return outs


# ---------------------------------------------------------------- verificación contra el procesador
def _cpu_job(args):
    params, semilla, rangos, cfg = args
    _poner_config(cfg)
    C.BIF_ANTICIPO = _BIF_ANTICIPO_DEF
    p, eg, bif = separar(params)
    S.BIF_PARAMS = bif
    try:
        return S.correr(p, semilla, rangos=rangos, espera_giro=eg)
    finally:
        S.BIF_PARAMS = {}


CAMPOS = ["ok", "avance", "pasos", "frev", "largas", "atascos", "perdidas", "seguir", "cruces", "rama", "n_rev",
          "pasos_rev", "rev16", "bif", "llegada", "pasos_man", "rev_man", "n_rev_man", "rev16_man", "atascos_man", "pasos_pausa"]
CONFIGS = {   # verificar con la V como antes y con la V real (aviso a 26 cm o sorteado, el carro para al avisar)
    "aviso 15 cm, sin parar (como antes)": dict(FRENO=0.6, ANTICIPO=None, ANTICIPO_V=None, PARAR_AVISO=False, PAUSA_SOLO_LADO=False, GIRO_AVISO=None, CORRIDO_AVISO=None),
    "V real: aviso 0,26 m y para": dict(FRENO=0.6, ANTICIPO=None, ANTICIPO_V=0.26, PARAR_AVISO=True, PAUSA_SOLO_LADO=False, GIRO_AVISO=None, CORRIDO_AVISO=None),
    "aviso sorteado 0,20-0,32 m y para": dict(FRENO=0.6, ANTICIPO=(0.20, 0.32), ANTICIPO_V=None, PARAR_AVISO=True, PAUSA_SOLO_LADO=False, GIRO_AVISO=None, CORRIDO_AVISO=None),
    "V medida: aviso -0,09..-0,03 m y para": dict(FRENO=0.6, ANTICIPO=(-0.09, -0.03), ANTICIPO_V=None, PARAR_AVISO=True, PAUSA_SOLO_LADO=False, GIRO_AVISO=None, CORRIDO_AVISO=None),
    "V medida + llegada inclinada ±25° y corrida ±3 cm": dict(FRENO=0.6, ANTICIPO=(-0.09, -0.03), ANTICIPO_V=None,
                                                             PARAR_AVISO=True, PAUSA_SOLO_LADO=False,
                                                             GIRO_AVISO=(-25.0, 25.0), CORRIDO_AVISO=(-0.03, 0.03)),
    "V medida + pausa solo si las ruedas cambian de lado": dict(FRENO=0.6, ANTICIPO=(-0.09, -0.03), ANTICIPO_V=None,
                                                               PARAR_AVISO=True, PAUSA_SOLO_LADO=True, GIRO_AVISO=None, CORRIDO_AVISO=None),
}


def verificar(n_cands=12, n_sem=60, procesos=None):
    from multiprocessing import Pool
    import entrenar_todo as E
    rng = random.Random(4242)
    actual = dict(S.conductor_actual(), espera_giro=2); actual.setdefault("ciclo_seguir", 3)
    cands = [actual, dict(actual, ciclo_seguir=10)] + [E.vecino(actual, rng, 0.15) for _ in range(n_cands // 2 - 1)]
    cands += [E.sortear(rng) for _ in range(n_cands - len(cands))]
    # la mitad con la maniobra de la V cambiada al azar (v3: acercar/entrar/volver; y algunas v2 con acercar_cm = 0)
    for i, c in enumerate(cands[len(cands) // 2:]):
        c.update({"bif_" + k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b))
                  for k, (t, a, b) in E.ESPACIO_V.items()})
        c["bif_volver"] = i % 2
        c["deriv_reset"] = (i // 2) % 2      # el arreglo del error viejo al retomar el control
        if i % 4 == 3:
            c["bif_acercar_cm"] = 0
        if i % 3 == 0:                    # v2 con los parámetros nuevos (atras_extra, por lado, atras_tronco)
            c.update(bif_atras_tronco=rng.randint(0, 20), bif_atras_tronco_der=rng.randint(-1, 20),
                     bif_atras_tronco_dos=rng.randint(0, 10))
            c.update(bif_reversa_max_cm=rng.choice([0, rng.randint(2, 25)]), bif_ventana_ad=rng.randint(0, 1),
                     bif_busca_fin=rng.randint(0, 15), bif_borde_min=rng.randint(0, 12), bif_post_bloqueo=rng.randint(0, 10),
                     bif_rev_presupuesto=rng.choice([0, rng.randint(1, 30)]), bif_post_avance=rng.randint(0, 20), bif_post_forzar=rng.randint(0, 1),
                     bif_cortar=rng.randint(0, 1), bif_avance_min=rng.randint(0, 20))
            c.update(bif_acercar_cm=0, bif_atras_extra=rng.randint(0, 8), bif_atras_extra_der=rng.randint(0, 14),
                     bif_reversa_der=rng.randint(-1, 16), bif_avance_der=rng.randint(-1, 22),
                     bif_buscar_atras_der=rng.randint(-1, 45), bif_acercar_der=0)
        elif i % 3 == 1:
            c.update(bif_acercar_der=rng.randint(0, 20), bif_atras_extra_der=rng.randint(0, 14))
    todo_ok = True
    with Pool(procesos or os.cpu_count()) as pool:
        for nom_cfg, cfg in CONFIGS.items():
            _poner_config(cfg)
            for nombre, rangos in (("normal", S.REAL), ("duro", E.DURO)):
                sems = list(range(777000, 777000 + n_sem))
                t0 = time.time()
                salida, datos = correr_crudo(cands, sems, rangos, pool)
                tg = time.time() - t0
                t0 = time.time()
                cpu = pool.map(_cpu_job, [(c, s, rangos, cfg) for c in cands for s in sems], chunksize=2)
                tc = time.time() - t0
                iguales = 0; total = 0; difs = {}; peor = 0.0
                for i, c in enumerate(cands):
                    rg = a_dicts(salida[i], datos)
                    rc = cpu[i * n_sem:(i + 1) * n_sem]
                    for a, b in zip(rg, rc):
                        total += 1
                        malos = [k for k in CAMPOS if (a[k] != b[k] if k in ("bif", "llegada") else abs(a[k] - b[k]) > 1e-12)]
                        iguales += not malos
                        for k in malos:
                            difs[k] = difs.get(k, 0) + 1
                    peor = max(peor, abs(S.puntaje(rc) - S.puntaje(rg)))
                print(f"{nom_cfg:38} {nombre:6}: vueltas IDÉNTICAS {iguales}/{total} ({iguales / total:.1%})  "
                      f"dif. puntaje {peor:.4f}  (GPU {tg:.1f} s, CPU {tc:.1f} s)"
                      + (f"  campos distintos: {difs}" if difs else ""), flush=True)
                todo_ok &= iguales == total
    print("\nVERIFICACIÓN", "OK" if todo_ok else "FALLÓ")
    return todo_ok


def velocidad(n_cands=2000, n_sem=50):
    import entrenar_todo as E
    S.FRENO = 0.6
    rng = random.Random(1)
    cands = [E.sortear(rng) for _ in range(n_cands)]
    sems = list(range(123000, 123000 + n_sem))
    _semillas(sems, S.REAL)
    correr_crudo(cands[:20], sems)          # compila y calienta
    t0 = time.time()
    correr_crudo(cands, sems)
    dt = time.time() - t0
    print(f"{n_cands * n_sem} vueltas en {dt:.1f} s -> {n_cands * n_sem / dt:.0f} vueltas/s (tanda {_tanda[0]})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verificar", action="store_true")
    ap.add_argument("--velocidad", action="store_true")
    ap.add_argument("--conductores", type=int, default=12)
    ap.add_argument("--vueltas", type=int, default=60)
    ap.add_argument("--procesos", type=int, default=None)
    a = ap.parse_args()
    if a.velocidad:
        velocidad()
    else:
        sys.exit(0 if verificar(a.conductores, a.vueltas, a.procesos) else 1)
