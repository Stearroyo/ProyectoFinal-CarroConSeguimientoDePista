"""Entrenamiento completo del conductor para correr en una computadora potente (desktop).

    py entrenar_todo.py --rapido        # 1-2 min: comprobar que todo funciona
    py entrenar_todo.py                 # ~2-3 h con 24 hilos (i7-13700K); en una laptop de 8 hilos ~3 veces más
    py entrenar_todo.py --horas 6       # más grande (escala el número de candidatos)
    py entrenar_todo.py --cpu           # sin la tarjeta gráfica (por defecto usa la GPU si hay CuPy y CUDA)

Con la GPU (sim_gpu.py, RTX 4070 Ti) el tamaño normal tarda unos minutos en vez de horas; las vueltas son
IDÉNTICAS a las del procesador (py sim_gpu.py --verificar). Con GPU, --horas 25 busca 10 veces más candidatos.

Usa el SIMULADOR REALISTA (sim_realista.py): emula el ciclo de la Pi (pausa de giro antes de cambiar de sentido),
fricción, patinaje, relieves, reflejos, motor que se pega, vibración y el freno calibrado con las corridas reales
(FRENO = 0,6). Busca los parámetros del conductor predictivo, ESPERA_GIRO y `ciclo_seguir` (cuántos pasos tiene que
seguir la cinta para que una maniobra cuente como buena; con 3 el carro daba 20 s de idas y vueltas en una curva).

Fases (cada una guarda su resultado, así un corte no pierde todo):
  1. muchos candidatos x pocas vueltas      (vecinos del actual + sorteados)
  2. los mejores + vecinos x más vueltas
  3. los mejores otra vez, vecinos más finos
  4. validación: finalistas + el ACTUAL x muchas vueltas NUEVAS (+ la versión "dura" del simulador)
Resultado en resultados_desktop/<fecha>/: RESUMEN.md (tabla) y resultados.json. Hay que hacer commit y push de esa
carpeta; Claude la revisa en la laptop, la valida con las corridas reales y la sube a la Pi.
"""
import argparse
import json
import os
import random
import sys
import time
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import config_carro as C  # noqa: E402
import optimizar_pista_real as O  # noqa: E402
import sim_realista as S  # noqa: E402

# La V como en la pista real: (01/12 ~14:50, V MEDIDA, TAREA_DESKTOP "PRIORIDAD AHORA") al contar el amarillo los
# sensores de cinta ya están 3-9 cm DESPUÉS de la división (aviso negativo, sorteado por semilla) y el carro PARA (la Pi
# pregunta la rama). Antes se suponía 0,20-0,32 m antes (era un dato falso).
SIM = dict(FRENO=0.6, ANTICIPO=(-0.09, -0.03), ANTICIPO_V=None, PARAR_AVISO=True, PAUSA_SOLO_LADO=False,
           GIRO_AVISO=None, CORRIDO_AVISO=None)
_BIF_ANTICIPO_DEF = C.BIF_ANTICIPO


def poner_sim(cfg=None):
    for k, v in (cfg or SIM).items():
        setattr(S, k, v)
    C.BIF_ANTICIPO = _BIF_ANTICIPO_DEF       # sim_realista.correr lo cambia y no lo devuelve


poner_sim()
ESPACIO = dict(O.ESPACIO, lado_ultimo=("real", 0.0, 0.3), espera_giro=("ent", 1, 3), ciclo_seguir=("ent", 3, 16),
               max_reversa=("ent", 10, 15))      # tope 15: pedido ("tiene que haber un límite en esa reversa")
ESPACIO.pop("inercia")
FIJOS = dict(inercia=0)   # en la Pi, pi_conducir crea el conductor con inercia=0 (ESPERA_GIRO > 0): no se entrena
# maniobra de la V v3 (bifurcacion_decidida.PARAMETROS) que se busca con --entrenar-v; en los candidatos van con el
# prefijo "bif_". volver queda en 0 (con 1 la derecha cae a 1-8 %); los de la v2 (buscar_atras, reversa, avance...)
# no se usan con acercar_cm > 0.
ESPACIO_V = dict(acercar_cm=("ent", 15, 40), entrar=("ent", 0, 10), entrar_der=("ent", 0, 12),
                 comprometido=("ent", 0, 1), ventana=("ent", 25, 70), busca=("ent", 0, 6), busca_atras=("ent", 0, 15),
                 umbral=("real", 0.25, 0.5), memoria=("ent", 0, 1))
# maniobra de la V v2 (acercar_cm = 0: con la V MEDIDA los sensores ya están dentro de la V al contar el amarillo),
# con --v2. Rangos de optimizar_v.py (laptop) + comprometido, memoria y los nuevos por lado (-1 = igual que la izquierda)
ESPACIO_V2 = dict(buscar_atras=("ent", 10, 45), reversa=("ent", 0, 20), giro_reversa=("ent", 0, 1),
                  avance_min=("ent", 0, 6), avance=("ent", 4, 22), cortar=("ent", 0, 1), ventana=("ent", 25, 70),
                  busca=("ent", 0, 5), busca_atras=("ent", 4, 20), umbral=("real", 0.28, 0.45),
                  atras_extra=("ent", 0, 8), atras_extra_der=("ent", 0, 14), comprometido=("ent", 0, 1),
                  memoria=("ent", 0, 1), buscar_atras_der=("ent", -1, 45), reversa_der=("ent", -1, 20),
                  avance_der=("ent", -1, 22), atras_tronco=("ent", 0, 20), atras_tronco_der=("ent", -1, 20),
                  atras_tronco_dos=("ent", 0, 10), reversa_max_cm=("ent", 0, 25), ventana_ad=("ent", 0, 1),
                  busca_fin=("ent", 0, 15), borde_min=("ent", 0, 12), post_bloqueo=("ent", 0, 10))
# pesos del puntaje. Con estos valores es igual a sim_realista.puntaje (el de siempre):
#   cruces = castigo por cruces bruscos / pasos siguiendo la cinta, rev16 = castigo por cada reversa de 16+ pasos
#   (hasta 10 por vuelta), rama = premio por acertar la rama: izq x fracción izquierda + (1 - izq) x fracción derecha
PESOS = dict(cruces=1.0, rev16=0.0, rama=0.0, izq=0.7)
# (01/12 ~16:30) con REAL recalibrado (más inercia, pega y fricción), el duro sube pega y fricción para seguir siendo
# más difícil que el normal (antes pega 0,1-0,35 y fricción 0,05-0,15, que ahora serían más suaves que REAL)
DURO = dict(S.REAL, vibra=(0.45, 0.70), golpe=(0.3, 0.9), golpe_grande=(0.01, 0.05), patina=(0.70, 0.95),
            brillo_min=(0.45, 0.9), pega=(0.2, 0.7), calib=(0.65, 1.15), friccion=(0.12, 0.35))
N_VERDE = 600              # vueltas por finalista "con verde" (en el procesador: el verde no está en la GPU)


def rama_lados(res):
    """Fracción de bifurcaciones por la rama pedida, izquierda y derecha (las que no llegó cuentan como falla)."""
    izq = [t for r in res for p_, t in r["bif"] if p_ == 1]
    der = [t for r in res for p_, t in r["bif"] if p_ == -1]
    return sum(t == 1 for t in izq) / max(1, len(izq)), sum(t == -1 for t in der) / max(1, len(der))


def rama_por_estado(res):
    """(TAREA_DESKTOP 16:10) aciertos por estado de llegada a la V (sim_realista._llegada): A = perdido en el hueco,
    B = sobre la cinta (uno o los dos sensores). Devuelve {(estado, lado): fracción} y la fracción de llegadas B."""
    c = {}
    for r in res:
        for (p_, t), lleg in zip(r["bif"], r.get("llegada", [])):
            if lleg[0] < 0:
                continue
            k = ("A" if lleg[0] == 0 else "B", p_)
            n = c.setdefault(k, [0, 0]); n[0] += t == p_; n[1] += 1
    frac = {k: v[0] / v[1] for k, v in c.items()}
    nb = sum(v[1] for k, v in c.items() if k[0] == "B"); nt = sum(v[1] for v in c.values())
    return frac, nb / max(1, nt)


PROF_CORTES = (16, 28)   # profundidad de llegada en puntos de la pista (x 0,005 m): < 8 cm, 8-14 cm, >= 14 cm


def rama_por_profundidad(res):
    """Aciertos por lado y por profundidad de llegada a la V (cuánto pasó la división al avisar)."""
    c = {}
    for r in res:
        for (p_, t), lleg in zip(r["bif"], r.get("llegada", [])):
            if lleg[0] < 0:
                continue
            z = 0 if lleg[2] < PROF_CORTES[0] else (1 if lleg[2] < PROF_CORTES[1] else 2)
            n = c.setdefault((z, p_), [0, 0]); n[0] += t == p_; n[1] += 1
    return {k: v[0] / v[1] for k, v in c.items() if v[1] >= 5}


ANG_CORTES = (0, 150)    # ángulo de llegada (décimas de grado, + = nariz a la izquierda): < 0°, 0-15°, >= 15°


def rama_por_angulo(res):
    """Aciertos por lado y por ángulo de llegada a la V (sim_realista: llegada[3])."""
    c = {}
    for r in res:
        for (p_, t), lleg in zip(r["bif"], r.get("llegada", [])):
            if lleg[0] < 0 or len(lleg) < 4:
                continue
            z = 0 if lleg[3] < ANG_CORTES[0] else (1 if lleg[3] < ANG_CORTES[1] else 2)
            n = c.setdefault((z, p_), [0, 0]); n[0] += t == p_; n[1] += 1
    return {k: v[0] / v[1] for k, v in c.items() if v[1] >= 5}


def dentro_fuera(res):
    """Métricas FUERA de la maniobra de la V (la conducción normal) y DENTRO (sim_realista: *_man)."""
    n = len(res)
    nrev_f = sum(r["n_rev"] - r["n_rev_man"] for r in res)
    return dict(atascos_fuera=sum(r["atascos"] - r["atascos_man"] for r in res) / n,
                rev16_fuera=sum(r["rev16"] - r["rev16_man"] for r in res) / max(1, nrev_f),
                atascos_dentro=sum(r["atascos_man"] for r in res) / n,
                rev_dentro=sum(r["rev_man"] for r in res) / n,
                pasos_dentro=sum(r["pasos_man"] for r in res) / n)


def resumir(res):
    out = S.resumen(res)
    out.update(dentro_fuera(res))
    P = sum(r["pasos"] for r in res)
    out["pausa"] = sum(r.get("pasos_pausa", 0) for r in res) / max(1, P)          # fracción en pausa de giro
    out["atascos_min"] = sum(r["atascos"] for r in res) / max(1e-9, P * C.DT / 60)
    for (z, p_), v in rama_por_profundidad(res).items():
        out[f"{'izq' if p_ == 1 else 'der'}_prof{z}"] = v
    for (z, p_), v in rama_por_angulo(res).items():
        out[f"{'izq' if p_ == 1 else 'der'}_ang{z}"] = v
    out["rama_izq"], out["rama_der"] = rama_lados(res)
    frac, fb = rama_por_estado(res)
    for e in ("A", "B"):
        out[f"izq_{e}"] = frac.get((e, 1)); out[f"der_{e}"] = frac.get((e, -1))
    out["llegadas_B"] = fb
    return out


def puntaje(res, pesos=None):
    p = dict(PESOS, **(pesos or {}))
    n = len(res)
    if p.get("modo") == "conductor":
        # (TAREA_DESKTOP 01/12 ~16:00, conducción normal) el puntaje de siempre + castigos extra a atascos, pausa de giro
        # y pérdidas de la cinta; barandas: ni más reversas de 16+ pasos, ni más cruces bruscos, ni completar menos que el
        # ACTUAL en las mismas vueltas.
        s = S.puntaje(res)
        P = sum(r["pasos"] for r in res)
        seg = sum(r["seguir"] for r in res)
        atascos = sum(r["atascos"] for r in res) / n
        pausa = sum(r.get("pasos_pausa", 0) for r in res) / max(1, P)
        perd = sum(r["perdidas"] for r in res) / max(1, seg)
        s -= p.get("x_atascos", 0.15) * atascos + p.get("x_pausa", 1.0) * pausa + p.get("x_perdidas", 1.0) * perd
        if "base_c" in p:
            b = p["base_c"]
            comp = sum(r["ok"] for r in res) / n
            nrev = sum(r["n_rev"] for r in res)
            rev16 = sum(r["rev16"] for r in res) / max(1, nrev)
            cruces = sum(r["cruces"] for r in res) / max(1, seg)
            s -= 3 * max(0.0, b["completa"] - 0.005 - comp)
            s -= 10 * max(0.0, rev16 - b["rev16"] - 0.002)
            s -= 3 * max(0.0, cruces - 1.03 * b["cruces"])
        return s
    if p.get("modo") == "min_profundidad":
        # (pedido de la usuaria: comportamientos EXCLUSIVOS de la V, sin conductas perjudiciales) la peor de izq/der en
        # cada profundidad de llegada; castigo si completa menos que el ACTUAL o izq < 98 %; y barandas: FUERA de la
        # maniobra (conducción normal) ni más atascos ni más reversas largas; DENTRO ni más reversa ni más atascos.
        izq, der = rama_lados(res)
        comp = sum(r["ok"] for r in res) / n
        bins = rama_por_angulo(res) if p.get("bins") == "angulo" else rama_por_profundidad(res)
        peor = min([izq, der] + list(bins.values()))
        s = peor - 3 * max(0.0, p["base"] - 0.005 - comp) - 3 * max(0.0, 0.98 - izq)
        if "base_df" in p:
            df, b = dentro_fuera(res), p["base_df"]
            s -= 2.0 * max(0.0, df["atascos_fuera"] - 1.02 * b["atascos_fuera"])
            s -= 10.0 * max(0.0, df["rev16_fuera"] - b["rev16_fuera"] - 0.0005)
            s -= 1.0 * max(0.0, df["atascos_dentro"] - 1.05 * b["atascos_dentro"] - 0.005)
            s -= 0.01 * max(0.0, df["rev_dentro"] - 1.05 * b["rev_dentro"])
        if p.get("x_rev_dentro"):
            # (01/12 ~19:50, pista: "se volvió a ir un montón hacia atrás" en la V) castigo por cada paso atrás DENTRO de la V
            s -= p["x_rev_dentro"] * dentro_fuera(res)["rev_dentro"]
        return s
    if p.get("modo") == "min_estado":
        # (TAREA_DESKTOP 16:10) la peor de las 4: izquierda/derecha llegando en el hueco (A) o sobre la cinta (B), con los
        # mismos castigos que min_rama (completa menos que el ACTUAL, izquierda total < 98 %)
        izq, der = rama_lados(res)
        frac, _ = rama_por_estado(res)
        comp = sum(r["ok"] for r in res) / n
        peor = min([izq, der] + list(frac.values()))
        s = peor - 3 * max(0.0, p["base"] - 0.005 - comp) - 3 * max(0.0, 0.98 - izq)
        if "base_atascos" in p:
            # barandas (pedido de la usuaria: no fomentar conductas perjudiciales): no puede ganar rama a costa de MÁS
            # atascos ni de más reversas largas (16+ pasos) que el ACTUAL en las mismas vueltas
            atascos = sum(r["atascos"] for r in res) / n
            nrev = sum(r["n_rev"] for r in res)
            rev16 = sum(r["rev16"] for r in res) / max(1, nrev)
            s -= 1.0 * max(0.0, atascos - 1.02 * p["base_atascos"])
            s -= 5.0 * max(0.0, rev16 - p["base_rev16"] - 0.002)
        return s
    if p.get("modo") == "min_rama":
        # (TAREA_DESKTOP, V medida) la PEOR de las dos ramas, castigando si completa menos que el ACTUAL (base, en las
        # mismas vueltas) o si la izquierda baja de 98 %. Igual que optimizar_v.puntaje (laptop).
        izq, der = rama_lados(res)
        comp = sum(r["ok"] for r in res) / n
        return min(izq, der) - 3 * max(0.0, p["base"] - 0.005 - comp) - 3 * max(0.0, 0.98 - izq)
    s = S.puntaje(res)
    s -= (p["cruces"] - 1.0) * sum(r["cruces"] / max(1, r["seguir"]) for r in res) / n
    s -= p["rev16"] * sum(min(r["rev16"], 10) for r in res) / n
    if p["rama"]:
        izq, der = rama_lados(res)
        s += p["rama"] * (p["izq"] * izq + (1 - p["izq"]) * der)
    return s


def _correr(args):
    import sim_gpu
    params, semilla, duro, cfg, verde = args
    poner_sim(cfg)
    p, eg, bif = sim_gpu.separar(params)
    S.BIF_PARAMS = bif
    v = None
    if verde:                                   # como validar_candidato.py: un verde en un momento al azar
        import pi_conducir as P
        v = (random.Random(semilla).randint(100, 700), P.RetrocesoVerde)
    try:
        return S.correr(p, semilla, rangos=DURO if duro else S.REAL, espera_giro=eg, verde=v)
    finally:
        S.BIF_PARAMS = {}


def evaluar(args):
    """(params, semillas, duro[, pesos[, cfg[, verde]]]) -> resumen + puntaje (en el procesador)."""
    params, semillas, duro = args[:3]
    pesos = args[3] if len(args) > 3 else None
    cfg = args[4] if len(args) > 4 else None
    verde = args[5] if len(args) > 5 else False
    res = [_correr((params, s, duro, cfg, verde)) for s in semillas]
    out = resumir(res); out["puntaje"] = round(puntaje(res, pesos), 4); out["params"] = params
    return out


def sortear(rng):
    return {k: (round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)) for k, (t, a, b) in ESPACIO.items()}


def vecino(base, rng, fuerza):
    c = dict(base)
    for k, (t, a, b) in ESPACIO.items():
        if k not in c:
            c[k] = round(rng.uniform(a, b), 3) if t == "real" else rng.randint(a, b)
        c[k] = min(b, max(a, c[k]))
        if rng.random() < 0.35:
            if t == "real":
                c[k] = round(min(b, max(a, c[k] + rng.gauss(0, fuerza * (b - a)))), 3)
            else:
                paso = max(1, round(fuerza * (b - a)))
                c[k] = min(b, max(a, c[k] + rng.randint(-paso, paso)))
    return c


def _pc(x):
    return "-" if x is None else f"{x:.0%}"


def linea_df(r):
    return (f"| {r.get('nombre', '')} | " + " | ".join(
        f"{_pc(r.get(f'izq_prof{z}'))} / {_pc(r.get(f'der_prof{z}'))}" for z in (0, 1, 2)) +
        f" | {r.get('atascos_fuera', 0):.3f} | {r.get('rev16_fuera', 0):.2%} | {r.get('atascos_dentro', 0):.3f} | "
        f"{r.get('rev_dentro', 0):.1f} | {r.get('pasos_dentro', 0):.1f} |")


def linea_ang(r):
    return (f"| {r.get('nombre', '')} | " + " | ".join(
        f"{_pc(r.get(f'izq_ang{z}'))} / {_pc(r.get(f'der_ang{z}'))}" for z in (0, 1, 2)) + " |")


def linea(r):
    return (f"| {r.get('nombre', '')} | {r['puntaje']} | {r['completa']:.1%} | {r['pasos']:.0f} | {r['reversa']:.0%} | "
            f"{r['rev_media']:.1f} | {r['rev_tope']:.1%} | {r['rev_cm_vuelta']:.0f} | {r['atascos']:.2f} | "
            f"{r['cruces_100']:.1f} | {r.get('rama_izq', 0):.0%} | {r.get('rama_der', 0):.0%} | "
            f"{_pc(r.get('izq_A'))} / {_pc(r.get('der_A'))} | {_pc(r.get('izq_B'))} / {_pc(r.get('der_B'))} | "
            f"{_pc(r.get('llegadas_B'))} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true", help="prueba de 1-2 min")
    ap.add_argument("--horas", type=float, default=2.5, help="tamaño aproximado (con 24 hilos)")
    ap.add_argument("--hilos", type=int, default=os.cpu_count())
    ap.add_argument("--cpu", action="store_true", help="no usar la tarjeta gráfica aunque esté (modo de antes)")
    ap.add_argument("--nombre", default="", help="se agrega al nombre de la carpeta de resultados")
    ap.add_argument("--tope-reversa", type=int, default=15, help="max_reversa no puede pasar de esto (15)")
    ap.add_argument("--anticipo", type=float, nargs=2, default=list(SIM["ANTICIPO"]),
                    help="dónde avisa la V, m (sorteado por semilla); en la pista real ~0,26")
    ap.add_argument("--no-parar", action="store_true", help="el carro NO para al ver el amarillo (como antes)")
    ap.add_argument("--entrenar-v", action="store_true", help="buscar también la maniobra de la V (bif_*)")
    ap.add_argument("--castigo-cruces", type=float, default=PESOS["cruces"])
    ap.add_argument("--castigo-rev16", type=float, default=PESOS["rev16"])
    ap.add_argument("--premio-rama", type=float, default=PESOS["rama"])
    ap.add_argument("--peso-izq", type=float, default=PESOS["izq"], help="peso de la rama izquierda en el premio")
    ap.add_argument("--solo-v", action="store_true", help="conductor fijo (el ACTUAL): solo se busca la V (bif_*)")
    ap.add_argument("--v2", action="store_true", help="buscar la V v2 (acercar_cm = 0) en vez de la v3")
    ap.add_argument("--puntaje-min-rama", action="store_true",
                    help="puntaje = min(izq, der) con castigo si completa menos que el ACTUAL o izq < 98 %%")
    ap.add_argument("--vueltas1", type=int, default=None, help="vueltas por candidato en la fase 1 (50)")
    ap.add_argument("--puntaje-conductor", action="store_true",
                    help="castigos extra a atascos, pausa de giro y pérdidas + barandas (rev 16+, cruces, completa)")
    ap.add_argument("--x-atascos", type=float, default=0.15, help="castigo extra por atasco por vuelta")
    ap.add_argument("--x-pausa", type=float, default=1.0, help="castigo por fracción de pasos en pausa de giro")
    ap.add_argument("--x-perdidas", type=float, default=1.0, help="castigo por pérdidas / pasos siguiendo")
    ap.add_argument("--x-rev-dentro", type=float, default=0.0,
                    help="castigo por paso atrás por vuelta DENTRO de la maniobra de la V (min-profundidad / min-angulo)")
    ap.add_argument("--puntaje-min-angulo", action="store_true",
                    help="como --puntaje-min-profundidad pero la peor rama por ÁNGULO de llegada a la V")
    ap.add_argument("--giro-aviso", type=float, nargs=2, default=None, help="llegada torcida a la V, grados (+ = izq)")
    ap.add_argument("--corrido-aviso", type=float, nargs=2, default=None, help="llegada corrida de lado, m (+ = izq)")
    ap.add_argument("--puntaje-min-profundidad", action="store_true",
                    help="puntaje = la peor de izq/der por profundidad de llegada, con barandas DENTRO/FUERA de la V")
    ap.add_argument("--barandas", action="store_true",
                    help="castigar si hay más atascos o más reversas de 16+ pasos que el ACTUAL (en las mismas vueltas)")
    ap.add_argument("--puntaje-min-estado", action="store_true",
                    help="puntaje = la peor de izq/der x llegada en el hueco/sobre la cinta (más castigos de min-rama)")
    ap.add_argument("--partir", nargs="*", default=[], help="resultados.json de entrenamientos anteriores: su "
                    "ganador entra como punto de partida")
    ap.add_argument("--fijar", nargs="*", default=[], help="parámetros fijos, no se buscan: p. ej. bif_comprometido=1")
    a = ap.parse_args()
    fijos = dict(FIJOS)
    for x in a.fijar:
        k, v = x.split("=", 1)
        fijos[k] = float(v) if "." in v else int(v)
    import bifurcacion_decidida as BD
    pesos = dict(cruces=a.castigo_cruces, rev16=a.castigo_rev16, rama=a.premio_rama, izq=a.peso_izq)
    if a.solo_v:
        a.entrenar_v = True
    ESPACIO["max_reversa"] = ("ent", ESPACIO["max_reversa"][1], a.tope_reversa)
    cfg = dict(SIM, ANTICIPO=tuple(a.anticipo), PARAR_AVISO=not a.no_parar,
               GIRO_AVISO=tuple(a.giro_aviso) if a.giro_aviso else None,
               CORRIDO_AVISO=tuple(a.corrido_aviso) if a.corrido_aviso else None)
    poner_sim(cfg)
    if a.v2:
        fijos.update(bif_acercar_cm=0, bif_volver=0)
    if a.puntaje_min_rama:
        pesos["modo"] = "min_rama"
    if a.puntaje_min_profundidad or a.puntaje_min_angulo:
        pesos["modo"] = "min_profundidad"
        if a.puntaje_min_angulo:
            pesos["bins"] = "angulo"
        pesos["x_rev_dentro"] = a.x_rev_dentro
        a.puntaje_min_rama = True
    if a.puntaje_conductor:
        pesos.update(modo="conductor", x_atascos=a.x_atascos, x_pausa=a.x_pausa, x_perdidas=a.x_perdidas)
        a.puntaje_min_rama = True             # calcula la base (el ACTUAL en las mismas vueltas)
    if a.puntaje_min_estado:
        pesos["modo"] = "min_estado"
        a.puntaje_min_rama = True             # usa la misma base (completa del ACTUAL)
    if a.entrenar_v:
        for k, v in (ESPACIO_V2 if a.v2 else ESPACIO_V).items():
            ESPACIO["bif_" + k] = v
    if a.solo_v:
        for k in [k for k in ESPACIO if not k.startswith("bif_")]:
            ESPACIO.pop(k)
    for k in fijos:
        ESPACIO.pop(k, None)
    import sim_gpu
    gpu = not a.cpu and sim_gpu.disponible()
    k = 0.02 if a.rapido else a.horas / 2.5
    N1, P1 = max(40, int(16000 * k)), (a.vueltas1 or 50) if not a.rapido else 8
    K2, N2, P2 = max(4, int(60 * k ** 0.5)), 12, 300 if not a.rapido else 16
    K3, N3, P3 = max(3, int(20 * k ** 0.5)), 20, 300 if not a.rapido else 16
    KF, PV = max(3, int(25 * k ** 0.5)), 3000 if not a.rapido else 40
    fecha = time.strftime("%Y%m%d_%H%M")
    carpeta = os.path.join(AQUI, "resultados_desktop", fecha + (f"_{a.nombre}" if a.nombre else "")
                           + ("_rapido" if a.rapido else ""))
    os.makedirs(carpeta, exist_ok=True)
    rng = random.Random(int(time.time()))
    actual = dict(S.conductor_actual(), espera_giro=2)
    actual.setdefault("ciclo_seguir", 3)
    manos = {"ACTUAL": actual,
             "actual + ciclo 10": dict(actual, ciclo_seguir=10),
             "actual + pulsos solo |e|<0,6": dict(actual, pulso_e=0.6),
             "actual + ciclo 10 + pulsos <0,6": dict(actual, ciclo_seguir=10, pulso_e=0.6)}
    for ruta in a.partir:
        r0 = json.load(open(ruta, encoding="utf-8"))["validacion"][0]["params"]
        if a.solo_v:
            # solo la V: el conductor es el ACTUAL y del ganador se toma SOLO su maniobra de la V (bif_*)
            r0 = dict(actual, **{k: v for k, v in r0.items() if k.startswith("bif_")})
        else:
            # sus bif_* se entrenaron con la V vieja (v2, aviso a 15 cm): no se usan (TAREA_DESKTOP §6)
            r0 = {k: v for k, v in r0.items() if not k.startswith("bif_")}
        manos["ganador " + os.path.basename(os.path.dirname(os.path.abspath(ruta)))] = r0

    def ajustar(c):
        """Dentro del espacio de búsqueda (tope de la reversa) y con la V actual si no la trae."""
        c = dict(c)
        if a.entrenar_v:
            for k in (ESPACIO_V2 if a.v2 else ESPACIO_V):
                c.setdefault("bif_" + k, BD.PARAMETROS[k])
        for k, (t, lo, hi) in ESPACIO.items():
            if k in c:
                c[k] = min(hi, max(lo, c[k]))
        c.update(fijos)
        return c
    if a.solo_v:                                        # conductor fijo: solo el ACTUAL (con la V v3 de base)
        manos = {n: c for n, c in manos.items() if n == "ACTUAL" or n.startswith("ganador ")}
    manos = {n: ajustar(c) for n, c in manos.items()}
    base = int(rng.random() * 1e6) * 10
    A = list(range(base, base + P1)); B = list(range(base + 100000, base + 100000 + P2))
    B2 = list(range(base + 200000, base + 200000 + P3)); V = list(range(base + 300000, base + 300000 + PV))
    t0 = time.time()

    def guardar(nombre, datos):
        json.dump(datos, open(os.path.join(carpeta, nombre), "w"), indent=1)

    motor = "GPU (sim_gpu.py)" if gpu else f"{a.hilos} hilos"
    config = dict(pesos=pesos, tope_reversa=a.tope_reversa, entrenar_v=a.entrenar_v, partir=a.partir, fijos=fijos,
                  sim=cfg, solo_v=a.solo_v)
    base_sorteo = manos["ACTUAL"] if a.solo_v else {}   # con --solo-v el sorteo es solo de la V
    print(f"{motor}. {a.nombre} {config}", flush=True)
    print(f"Fase 1: {N1} candidatos x {P1} vueltas", flush=True)
    pfn = lambda res: puntaje(res, pesos)  # noqa: E731
    with Pool(a.hilos) as pool:
        def base_actual(sems, duro, verde=False):
            """min_rama: completa del ACTUAL en esas mismas vueltas (la base del castigo)."""
            if not a.puntaje_min_rama:
                return
            if gpu and not verde:
                r = sim_gpu.evaluar([manos["ACTUAL"]], sems, DURO if duro else S.REAL, pool, resumir=resumir)[0]
            else:
                m = max(1, min(a.hilos, len(sems)))
                r = pool.map(evaluar, [(manos["ACTUAL"], sems[i::m], duro, None, cfg, verde) for i in range(m)],
                             chunksize=1)
                r = {k: sum(x[k] * len(sems[i::m]) for i, x in enumerate(r)) / len(sems)
                     for k in ("completa", "atascos", "rev_tope", "atascos_fuera", "rev16_fuera", "atascos_dentro",
                               "rev_dentro", "cruces_100")}   # (las tasas: promedio aproximado por vueltas)
            pesos["base"] = r["completa"]
            if "cruces_100" in r and "rev_tope" in r:
                pesos["base_c"] = dict(completa=r["completa"], rev16=r["rev_tope"], cruces=r["cruces_100"] / 100)
            if "atascos_fuera" in r:
                pesos["base_df"] = {k: r[k] for k in ("atascos_fuera", "rev16_fuera", "atascos_dentro", "rev_dentro")}
            if "atascos" in r and a.barandas:
                pesos["base_atascos"] = r["atascos"]; pesos["base_rev16"] = r["rev_tope"]

        def ev(cs, sems, duro):
            base_actual(sems, duro)
            if gpu:
                return sim_gpu.evaluar(cs, sems, DURO if duro else S.REAL, pool, puntaje=pfn, resumir=resumir)
            return pool.map(evaluar, [(c, sems, duro, pesos, cfg) for c in cs], chunksize=1)

        cands = list(manos.values()) + [vecino(rng.choice(list(manos.values())), rng, 0.15) for _ in range(N1 // 3)] \
            + [dict(base_sorteo, **sortear(rng), **fijos) for _ in range(N1 - N1 // 3)]
        r1 = []
        base_actual(A, False)
        if gpu:
            paso = max(1, len(cands) // 20)
            for i in range(0, len(cands), paso):
                r1 += sim_gpu.evaluar(cands[i:i + paso], A, S.REAL, pool, puntaje=pfn, resumir=resumir)
                m = max(r1, key=lambda x: x["puntaje"])
                print(f"  {len(r1)}/{len(cands)} mejor {m['puntaje']} completa {m['completa']:.2f} "
                      f"({time.time() - t0:.0f} s)", flush=True)
        else:
            for i, r in enumerate(pool.imap_unordered(evaluar, [(c, A, False, pesos, cfg) for c in cands],
                                                      chunksize=4), 1):
                r1.append(r)
                if i % max(1, N1 // 20) == 0:
                    m = max(r1, key=lambda x: x["puntaje"])
                    print(f"  {i}/{len(cands)} mejor {m['puntaje']} completa {m['completa']:.2f} "
                          f"({time.time() - t0:.0f} s)", flush=True)
        r1.sort(key=lambda x: -x["puntaje"]); guardar("fase1.json", r1[:300])
        sem = [x["params"] for x in r1[:K2]]
        c2 = sem + [vecino(s, rng, 0.08) for s in sem for _ in range(N2)]
        print(f"Fase 2: {len(c2)} x {P2} ({time.time() - t0:.0f} s)", flush=True)
        r2 = sorted(ev(c2, B, False), key=lambda x: -x["puntaje"])
        guardar("fase2.json", r2[:100])
        sem = [x["params"] for x in r2[:K3]]
        c3 = sem + [vecino(s, rng, 0.04) for s in sem for _ in range(N3)]
        print(f"Fase 3: {len(c3)} x {P3} ({time.time() - t0:.0f} s)", flush=True)
        r3 = sorted(ev(c3, B2, False), key=lambda x: -x["puntaje"])
        guardar("fase3.json", r3[:100])
        fin = []
        for x in r2[:KF // 2] + r3[:KF]:
            if x["params"] not in fin:
                fin.append(x["params"])
        nombres = [f"finalista {i + 1}" for i in range(len(fin))] + list(manos)
        fin += list(manos.values())
        print(f"Validación: {len(fin)} x {PV} vueltas nuevas, normal y dura ({time.time() - t0:.0f} s)", flush=True)
        rv = ev(fin, V, False)
        rd = ev(fin, V[: PV // 2], True)
        nv = N_VERDE if not a.rapido else 16
        print(f"Con verde (procesador): {len(fin)} x {nv} ({time.time() - t0:.0f} s)", flush=True)
        base_actual(V[:nv], False, verde=True)
        rg = pool.map(evaluar, [(c, V[:nv], False, pesos, cfg, True) for c in fin], chunksize=1)
    for n, r, d, g in zip(nombres, rv, rd, rg):
        r["nombre"] = n; d["nombre"] = n; g["nombre"] = n
        r["duro"] = {k: v for k, v in d.items() if k != "params"}
        r["verde"] = {k: v for k, v in g.items() if k != "params"}
    rv.sort(key=lambda x: -(x["puntaje"] + 0.5 * x["duro"]["puntaje"]))
    guardar("resultados.json", dict(validacion=rv, segundos=round(time.time() - t0), hilos=a.hilos, gpu=gpu, config=config,
                                    tamaños=dict(N1=N1, P1=P1, P2=P2, P3=P3, PV=PV, verde=nv)))
    json.dump(rv[0]["params"], open(os.path.join(carpeta, "mejor.json"), "w"), indent=1)
    enc = ["| Conductor | Puntaje | Completa | Pasos | Reversa | Media rev | Rev 16+ | cm atrás/vuelta | Atascos | "
           "Cruces/100 | Rama izq | Rama der | Izq/der llegando en el hueco (A) | Izq/der llegando sobre la cinta (B) | "
           "Llegadas B |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    lin = ["# Entrenamiento en el desktop", "", f"{fecha}, {motor}, {time.time() - t0:.0f} s. "
           f"Validación en {PV} vueltas nuevas (simulador normal) y {PV // 2} en el duro.", "",
           f"Variante: {a.nombre or '-'}. Configuración: `{json.dumps(config, ensure_ascii=False)}`", "",
           "## Simulador normal", ""] + enc + [linea(r) for r in rv] + \
          ["", "## Simulador normal: rama por profundidad de llegada y conducción DENTRO / FUERA de la maniobra de la V", "",
           "| Conductor | Izq/der < 8 cm | Izq/der 8-14 cm | Izq/der >= 14 cm | Atascos fuera | Rev 16+ fuera | "
           "Atascos dentro | Pasos atrás dentro | Pasos dentro |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"] + [linea_df(r) for r in rv] + \
          ["", "## Simulador normal: rama izq / der por ÁNGULO de llegada a la V (+ = nariz a la izquierda)", "",
           "| Conductor | < 0° | 0-15° | >= 15° |", "| --- | --- | --- | --- |"] + [linea_ang(r) for r in rv] + \
          ["", "## Simulador duro (más golpes, reflejos, vibración y pegues)", ""] + enc + \
          [linea(dict(r["duro"], nombre=r["nombre"])) for r in rv] + \
          ["", f"## Con verde (procesador, {nv} vueltas: retroceder 3 s en un momento al azar)", ""] + enc + \
          [linea(dict(r["verde"], nombre=r["nombre"])) for r in rv] + \
          ["", "Mejor (orden: puntaje normal + la mitad del duro; también en mejor.json):", "", "```",
           json.dumps(rv[0]["params"], indent=1), "```"]
    open(os.path.join(carpeta, "RESUMEN.md"), "w", encoding="utf-8").write("\n".join(lin))
    print("\n".join(lin))
    print(f"\nListo. Ahora: git add resultados_desktop && git commit -m \"Entrenamiento {fecha}\" && git push")


if __name__ == "__main__":
    main()
