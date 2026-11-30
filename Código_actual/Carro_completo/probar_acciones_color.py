"""Prueba en el simulador las ACCIONES DE COLOR en distintas situaciones (rectas, curvas, esquinas, V).

    py probar_acciones_color.py            # ~800 pistas por variante, con la física sorteada (perfil logs2)
    py probar_acciones_color.py --rapido

En cada pista, en un momento al azar (cuando el carro va siguiendo la línea, como al pasar una marca) se
hace una acción y se mira si el carro termina la pista igual que sin la acción:
  - nada                 (referencia)
  - retroceder recto     3 s hacia atrás con las ruedas rectas y luego sigue
  - retroceder camino    3 s hacia atrás DESHACIENDO los últimos movimientos (mismo giro, al revés)
  - retroceder siguiendo 3 s hacia atrás girando para que los sensores sigan sobre la cinta
                         (atrás, girar las ruedas al lado CONTRARIO de la cinta lleva la nariz hacia ella)
  - retroceder + buscar  lo mismo y, si al terminar no ve la cinta, ADELANTE girando hacia el último lado
                         donde la vio hasta encontrarla (máx. 2 s). Sin esto el conductor cree que la perdió
                         y sigue retrocediendo
  - velocidad x2         desde ese momento va al doble de velocidad
  - velocidad x2 rectas  el doble solo con las ruedas rectas; al girar o en reversa, la velocidad 1
  - frenar               10 s quieto (en el simulador el carro no se mueve: sirve para ver que el
                         conductor sigue bien después de la pausa)
Resultados en pruebas_acciones_color/RESUMEN.md.
"""
import argparse
import json
import math
import os
import random
import sys
import time
from collections import deque
from multiprocessing import Pool

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import config_carro as C  # noqa: E402
import optimizar_conductor as O  # noqa: E402

PASOS_RETRO = int(3.0 / C.DT)       # 3 s
PASOS_FRENAR = int(10.0 / C.DT)     # 10 s


def plan_deshacer(historia, pasos_total, razon):
    """Acciones para volver por el mismo camino: las últimas acciones al revés (misma dirección de las
    ruedas, sentido contrario), cada una repetida `razon` veces (la reversa es más lenta)."""
    from comun import ACTIONS
    plan, acumulado = [], 0.0
    for a in reversed(historia):
        d, g = ACTIONS[a]
        acumulado += razon
        while acumulado >= 1 and len(plan) < pasos_total:
            plan.append(ACTIONS.index((-d, g))); acumulado -= 1
        if len(plan) >= pasos_total:
            break
    while len(plan) < pasos_total:              # si no alcanzó la historia: recto hacia atrás
        plan.append(ACTIONS.index((-1, 0)))
    return plan


def accion_reversa_siguiendo(perc, lado):
    """Reversa que sigue la cinta con los sensores de adelante. lado: último lado donde se vio (1 izq)."""
    from comun import ACTIONS
    if perc.is_lost:
        g = -lado
    elif abs(perc.e) > 0.2:
        g = -1 if perc.e > 0 else 1
    else:
        g = 0
    return ACTIONS.index((-1, g))


def correr(args):
    variante, tipo, semilla = args
    import simulador
    import conductor_predictivo as CP
    from comun import ACTIONS, ConductorConBifurcacion
    O._preparar_proceso("logs2")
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
    pol = ConductorConBifurcacion(CP.crear("predictivo"), int(C.BIF_SEG / C.DT))
    pol.reiniciar()
    rng2 = random.Random(semilla * 13 + 5)
    paso_evento = rng2.randint(60, 600)          # entre 3 s y 30 s
    historia = deque(maxlen=400)
    plan = []; hecho = False; seguidos = 0; siguiendo = 0; lado = 1; buscar = 0; con_buscar = False
    v_base = env.v_ad; rectas = False
    done = ok = False; pasos = 0
    while not done:
        # la marca "aparece" cuando ya pasó paso_evento y va siguiendo la línea (no en medio de una
        # maniobra): las marcas se ponen en tramos donde el carro va bien
        seguidos = seguidos + 1 if not env.perc.is_lost and ACTIONS[env.perc.last_a][0] > 0 else 0
        if not env.perc.is_lost and abs(env.perc.e) > 0.2:
            lado = 1 if env.perc.e > 0 else -1
        if not hecho and pasos >= paso_evento and seguidos >= 10:
            hecho = True
            if variante == "retroceder recto":
                plan = [ACTIONS.index((-1, 0))] * PASOS_RETRO
            elif variante == "retroceder camino":
                plan = plan_deshacer(list(historia), PASOS_RETRO, env.v_ad / env.v_at)
            elif variante in ("retroceder siguiendo", "retroceder + buscar") or variante.startswith("retroceder lento"):
                siguiendo = PASOS_RETRO; con_buscar = variante == "retroceder + buscar"
                if variante.startswith("retroceder lento"):      # "retroceder lento 0.5": reversa más lenta
                    v_at_normal = env.v_at; env.v_at *= float(variante.split()[-1])
            elif variante == "velocidad x2":
                env.v_ad *= 2
            elif variante == "velocidad x2 rectas":
                rectas = True
            elif variante == "frenar":
                pass                             # el carro quieto: el simulador no avanza
        if plan:
            a = plan.pop(0); propio = False
        elif siguiendo:
            a = accion_reversa_siguiendo(env.perc, lado); siguiendo -= 1; propio = False
            if siguiendo == 0 and variante.startswith("retroceder lento"):
                env.v_at = v_at_normal
            if siguiendo == 0 and con_buscar:
                buscar = int(2.0 / C.DT)
        elif buscar and env.perc.is_lost:
            a = ACTIONS.index((1, lado)); buscar -= 1; propio = False
        else:
            a = pol(env.perc); propio = True
        if rectas:
            env.v_ad = 2 * v_base if ACTIONS[a][1] == 0 else v_base
        _, _, done, ok = env.step(a)
        if propio:
            historia.append(a)
        if env.aviso_bif is not None:
            pol.avisar(env.aviso_bif)
        pasos += 1
    return variante, tipo, ok, env.idx / len(env.tr), hecho


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    ap.add_argument("--procesos", type=int, default=os.cpu_count() or 4)
    a = ap.parse_args()
    n = 120 if a.rapido else 800
    variantes = ["nada", "retroceder recto", "retroceder camino", "retroceder siguiendo", "retroceder + buscar",
                 "retroceder lento 0.7", "retroceder lento 0.5", "retroceder lento 0.35",
                 "velocidad x2",
                 "velocidad x2 rectas", "frenar"]
    pistas = O.lista_pistas(424242, n)
    tareas = [(v, t, s) for v in variantes for t, s in pistas]
    t0 = time.time()
    with Pool(a.procesos) as pool:
        res = pool.map(correr, tareas, chunksize=8)
    tabla = {}
    for v, tipo, ok, av, hecho in res:
        d = tabla.setdefault(v, {"n": 0, "ok": 0, "av": 0.0, "por": {}})
        d["n"] += 1; d["ok"] += ok; d["av"] += av
        p = d["por"].setdefault(tipo, [0, 0]); p[0] += 1; p[1] += ok
    tipos = [t for t, _ in O.MEZCLA]
    lineas = ["# Acciones de color en el simulador", "",
              f"{n} pistas por variante (física sorteada, perfil logs2). La acción ocurre en un momento al azar "
              f"con el carro siguiendo la línea. Tiempo: {time.time() - t0:.0f} s.", "",
              "| Variante | Completadas | Avance | " + " | ".join(tipos) + " |",
              "| --- | --- | --- | " + " | ".join("---" for _ in tipos) + " |"]
    for v in variantes:
        d = tabla[v]
        por = " | ".join(f"{100 * d['por'].get(t, [1, 0])[1] / max(1, d['por'].get(t, [1, 0])[0]):.0f}%" for t in tipos)
        lineas.append(f"| {v} | {100 * d['ok'] / d['n']:.0f}% | {100 * d['av'] / d['n']:.0f}% | {por} |")
    texto = "\n".join(lineas)
    print(texto)
    os.makedirs(os.path.join(AQUI, "pruebas_acciones_color"), exist_ok=True)
    with open(os.path.join(AQUI, "pruebas_acciones_color", "RESUMEN.md"), "w", encoding="utf-8") as fh:
        fh.write(texto + "\n")
    with open(os.path.join(AQUI, "pruebas_acciones_color", "resultados.json"), "w", encoding="utf-8") as fh:
        json.dump(tabla, fh, indent=1)


if __name__ == "__main__":
    main()
