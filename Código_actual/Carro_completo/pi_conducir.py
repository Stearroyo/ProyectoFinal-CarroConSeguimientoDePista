"""Fases 6, 7 y 8: manejar el carro real sobre la pista.

    python3 pi_conducir.py predictivo            # RECOMENDADO: conductor predictivo (memoria del lado + giro sostenido)
    python3 pi_conducir.py regla                 # Fase 6: regla de 3 tiempos (base de comparación)
    python3 pi_conducir.py tabla                 # Fase 7: tabla Q entrenada (q_tabla.npy)
    python3 pi_conducir.py regla --sin-motores   # solo muestra qué haría, sin moverse
    python3 pi_conducir.py predictivo --simulado --pista foto          # probar en la PC
    python3 pi_conducir.py predictivo --simulado --pista foto --colores-sim # ... con marcas de color

Cada ciclo (20 por segundo): leer sensores -> calcular estado -> elegir acción -> ejecutarla.

COLORES (sensor TCS3200 en el ESP32): al ENTRAR a un segmento rojo, verde o azul se hace lo que diga
config_colores.py. Con "preguntar", el carro frena y pregunta en la interfaz: seguir, parar,
rama izquierda/derecha, frenar un rato, retroceder o cambiar de velocidad.

BIFURCACIONES EN V: cuando llega el aviso, durante BIF_SEG el carro sigue el borde de la cinta del
lado pedido y así entra en esa rama. El aviso puede venir de la respuesta a un color, de la cámara
(llamando a `avisar_bifurcacion(lado)`) o del teclado.

Mientras corre, escribe y presiona Enter:
    i / d = tomar ya la rama izquierda / derecha     b = la rama de --rama
    v = cambiar de velocidad (1 <-> 2)               p = parar la corrida

Se detiene solo si: pasa PARO_SIN_LINEA_SEG sin ver la línea, se acaba TIEMPO_MAX_SEG,
el ESP deja de mandar lecturas, o presionas Ctrl+C.
Cada corrida queda guardada en registros/ (lecturas, estado, acción, color) para ver dónde falla.
"""
import argparse
import csv
import os
import queue
import sys
import threading
import time

import config_carro as C
import config_colores as CC
from comun import (ACTIONS, CONDUCTORES, NOMBRES, VERSION_ESTADO, ConductorConBifurcacion,
                   Percepcion, conductor_tabla)
from interfaz import InterfazAuto, InterfazTerminal
from pi_hardware import AMARILLO, Calibracion, abrir_esp, crear_actuador, nombre_color

ROJO, VERDE, AZUL = 2, 3, 4
RESPUESTA_DE_ACCION = {"rama_izq": "izq", "rama_der": "der", "rama_elegida": "rama",
                       "cambiar_velocidad": "velocidad"}


def cargar_conductor(modo, ruta_tabla):
    if modo == "predictivo":
        from conductor_predictivo import crear
        return crear("predictivo", busqueda=C.BUSQUEDA_PI), VERSION_ESTADO
    if modo != "tabla":
        return CONDUCTORES[modo], VERSION_ESTADO
    import numpy as np
    from entrenar import cargar_tabla                # avisa si las medidas no coinciden
    if not os.path.exists(ruta_tabla):
        raise SystemExit(f"No existe {ruta_tabla}. Entrénala en la PC (py entrenar.py entrenar) y cópiala aquí.")
    Q, version = cargar_tabla(ruta_tabla)
    print(f"Tabla {ruta_tabla} cargada: {Q.shape[0]} estados x {Q.shape[1]} acciones, "
          f"{int((np.abs(Q).sum(axis=1) > 0).sum())} estados visitados en el entrenamiento, "
          f"estado versión {version}.")
    return conductor_tabla(Q), version


# El ESP de la corrida en curso (la interfaz lo usa para mandar ajustes mientras anda). None = no corre.
esp_actual = None

# Avisos de bifurcación: 1 = rama izquierda, -1 = rama derecha, None = la rama ya elegida.
_avisos = queue.Queue()
# Todo lo que se escribe en la terminal (lo leen el ciclo principal y la interfaz).
_teclado = queue.Queue()


def avisar_bifurcacion(lado=None):
    """Para conectar la cámara: llamar cuando detecte la V.
    lado: 1 = izquierda, -1 = derecha, None = la que se eligió antes (color o --rama)."""
    _avisos.put(lado)


def escuchar_teclado():
    def leer():
        for linea in sys.stdin:
            _teclado.put(linea)
    threading.Thread(target=leer, daemon=True).start()


def enviar_orden(texto):
    """Lo mismo que escribir en la terminal mientras corre: 'i', 'd', 'b', 'v', 'v1', 'v2',
    'ri' / 'rd' (cambiar la rama elegida sin tomarla todavía) o 'p' (parar). Lo usa la interfaz."""
    _teclado.put(texto)


def crear_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("modo", choices=["predictivo", "regla", "tabla", "adelante"])
    p.add_argument("--bifurcacion", choices=["decidida", "borde", "v2"], default="decidida",
                   help="maniobra para elegir rama: 'decidida' (atrás girando y adelante al tope hacia la rama; "
                        "entrenada con entrenar_bifurcacion.py para la marca amarilla real), 'borde' o 'v2' "
                        "(mejor si las ruedas giran 22° o más; ver bifurcacion_v2.py)")
    p.add_argument("--tabla", default=C.ARCHIVO_TABLA)
    p.add_argument("--sin-motores", action="store_true", help="no mover el carro, solo mostrar")
    p.add_argument("--simulado", action="store_true", help="usar el simulador en vez del carro")
    p.add_argument("--semilla", type=int, default=1, help="pista del simulador")
    p.add_argument("--pista", choices=["curvas", "esquinas", "foto", "mixta"], default=C.TIPO_PISTA,
                   help="tipo de pista del simulador")
    p.add_argument("--colores-sim", action="store_true",
                   help="con --simulado: marca verde antes de cada V y la interfaz responde sola")
    p.add_argument("--rama", choices=["izq", "der"], default="izq",
                   help="rama por defecto (tecla 'b' y avisos de la cámara sin lado)")
    p.add_argument("--tiempo-real", action="store_true", help="con --simulado, ir a 20 pasos por segundo")
    p.add_argument("--silencio", action="store_true", help="no imprimir cada paso")
    return p


def main(argv=None):
    correr(crear_parser().parse_args(argv))


def correr(a, interfaz=None, estado=None):
    """Una corrida completa. `a` son las opciones (como las de la línea de comandos).
    interfaz: quién responde cuando aparece un color con "preguntar" (None = la terminal).
    estado: si se da un diccionario, se va llenando en cada paso (lo lee la interfaz gráfica)."""
    for cola in (_avisos, _teclado):              # descartar órdenes viejas de otra corrida
        while not cola.empty():
            cola.get()
    if estado is not None:
        estado.update(corriendo=True, fin=None, t=0.0)
    base, version = cargar_conductor(a.modo, a.tabla)
    if a.bifurcacion == "decidida":
        from bifurcacion_decidida import ConductorBifurcacionDecidida
        conductor = ConductorBifurcacionDecidida(base)
    elif a.bifurcacion == "v2":
        from bifurcacion_v2 import ConductorBifurcacionV2
        conductor = ConductorBifurcacionV2(base)
    else:
        conductor = ConductorConBifurcacion(base, int(C.BIF_SEG / C.DT))
    conductor.reiniciar()
    if a.simulado:
        esp = abrir_esp(True, semilla=a.semilla, tiempo_real=a.tiempo_real, pista=a.pista,
                        colores=a.colores_sim)
        cal = esp.calibracion()
    else:
        cal = Calibracion.cargar()
        esp = abrir_esp()
    act = crear_actuador(esp)
    global esp_actual
    esp_actual = None if a.simulado else esp
    if not a.simulado:
        esp.enviar_texto("A,L")                   # los ajustes del ESP32 quedan en el resumen de la corrida
    if interfaz is None:
        if a.simulado and a.colores_sim:
            interfaz = InterfazAuto(lambda color, cont: "izq" if (esp.lado_pedido or 1) > 0 else "der")
        else:
            interfaz = InterfazTerminal(_teclado)
            if not a.simulado:
                escuchar_teclado()

    os.makedirs(C.CARPETA_REGISTROS, exist_ok=True)
    nombre = f"{time.strftime('%Y%m%d_%H%M%S')}_{a.modo}{'_sim' if a.simulado else ''}.csv"
    ruta_log = os.path.join(C.CARPETA_REGISTROS, nombre)
    log = open(ruta_log, "w", newline="")
    w = csv.writer(log)
    w.writerow(["t", "crudo_izq", "crudo_der", "izq", "der", "error", "perdida", "lado", "estado", "accion",
                "nombre", "bifurcacion", "color", "evento"])

    perc = Percepcion(version)
    pasos = 0; reversa = 0; sin_linea_desde = None; motivo = "Ctrl+C"
    rama_elegida = 1 if a.rama == "izq" else -1
    velocidad = 1
    eventos = []                                  # (t, texto) para el resumen
    cuenta_acciones = {}
    forzada = None; forzada_hasta = 0.0           # acción forzada por un color (frenar / retroceder)
    color_antes = esp.color; evento = ""
    ignorar_hasta = {}                            # color -> hasta cuándo se ignora (enfriamiento)
    cuentas = {"ROJO": 0, "VERDE": 0, "AZUL": 0, "AMARILLO": 0}   # segmentos de esta corrida
    if hasattr(esp, "reiniciar_contadores"):
        esp.reiniciar_contadores()                # el conteo empieza en 0 en cada corrida
    if not a.simulado:
        print(f"Modo '{a.modo}'{' SIN MOTORES' if a.sin_motores else ''}. Arranca en 3 s... (Ctrl+C para parar)")
        time.sleep(3)
    t0 = time.time()

    def reloj():
        return (pasos * C.DT) if a.simulado else (time.time() - t0)

    def aplicar(respuesta):
        """Hace lo que se decidió (por config_colores.py, la interfaz o el teclado).
        Devuelve un motivo si hay que terminar la corrida."""
        nonlocal rama_elegida, velocidad, forzada, forzada_hasta
        t = reloj()
        if respuesta in ("izq", "der", "rama"):
            if respuesta != "rama":                 # "rama" = la que ya estaba elegida
                rama_elegida = 1 if respuesta == "izq" else -1
            if CC.RAMA_AL_RESPONDER:
                conductor.avisar(rama_elegida)
        elif respuesta == "frenar":
            forzada, forzada_hasta = "frenar", t + CC.FRENAR_SEG
        elif respuesta == "retroceder":
            forzada, forzada_hasta = "retroceder", t + CC.RETROCEDER_SEG
        elif respuesta in ("velocidad", "v1", "v2"):
            velocidad = (3 - velocidad) if respuesta == "velocidad" else int(respuesta[1])
            esp.velocidad(velocidad)
            print(f"\n  velocidad {velocidad}" + ("  (OJO: la tabla se entrenó con la velocidad 1)"
                                                  if velocidad == 2 and a.modo == "tabla" else ""))
        elif respuesta == "parar":
            return "se pidió parar"
        return None

    try:
        crudo = esp.esperar_lectura()
        if crudo is None:
            raise RuntimeError("No llegan lecturas del ESP.")
        perc.reiniciar(*cal.normalizar(crudo))
        while True:
            t = reloj()
            # 1) elegir y ejecutar la acción para este estado
            lenta = False
            if forzada is not None and t < forzada_hasta:
                if forzada == "frenar":
                    accion = ACTIONS.index((1, 0)); parar_ahora = True
                else:                                 # retroceder siguiendo la cinta, más lento
                    accion = accion_reversa_siguiendo(perc); parar_ahora = False; lenta = True
            else:
                forzada = None
                accion = conductor(perc); parar_ahora = False
            s = perc.estado()
            if a.sin_motores or parar_ahora:
                act.parar()
            elif lenta and hasattr(act, "reversa_lenta"):
                act.reversa_lenta(ACTIONS[accion][1])
            else:
                act.accion(accion)
            nombre_accion = "frenado" if parar_ahora else NOMBRES[accion]
            cuenta_acciones[nombre_accion] = cuenta_acciones.get(nombre_accion, 0) + 1
            if evento:
                eventos.append((round(t, 2), evento))
            w.writerow([round(t, 3), *crudo, round(perc.l, 3), round(perc.r, 3), round(perc.e, 3),
                        int(perc.is_lost), perc.side, s, accion, "frenado" if parar_ahora else NOMBRES[accion],
                        conductor.lado if conductor.activo else 0, nombre_color(esp.color), evento])
            evento = ""
            pasos += 1; reversa += (ACTIONS[accion][0] < 0) and not parar_ahora
            if estado is not None:
                estado.update(t=t, izq=perc.l, der=perc.r, error=perc.e, perdida=perc.is_lost,
                              accion="frenado" if parar_ahora else NOMBRES[accion],
                              bifurcacion=(conductor.lado if conductor.activo else 0),
                              rama_elegida=rama_elegida, velocidad=velocidad,
                              color=nombre_color(esp.color),
                              contadores=(cuentas["ROJO"], cuentas["VERDE"], cuentas["AZUL"]),
                              amarillos=cuentas["AMARILLO"],
                              reversa=reversa / pasos)
            if not a.silencio:
                print(f"\r t {t:6.1f}s  izq {perc.l:.2f} der {perc.r:.2f} error {perc.e:+.2f} "
                      f"{'PERDIDA ' if perc.is_lost else '        '} estado {s:3d} -> "
                      f"{'frenado' if parar_ahora else NOMBRES[accion]:<16}"
                      f"{(' V-' + ('izq' if conductor.lado > 0 else 'der')) if conductor.activo else '      '}"
                      f" {nombre_color(esp.color):<6}", end="", flush=True)

            # 2) esperar la siguiente lectura (marca el ritmo de 20 por segundo)
            crudo = esp.esperar_lectura()
            if crudo is None:
                if a.simulado:
                    motivo = "COMPLETÓ la pista" if esp.completo else "se salió de la pista (simulador)"
                else:
                    motivo = f"el ESP dejó de mandar lecturas por {C.SIN_LECTURAS_SEG} s"
                break
            perc.actualizar(*cal.normalizar(crudo), accion)
            t = reloj()

            # 3) avisos de bifurcación (cámara o simulador) y teclado
            if a.simulado and not a.colores_sim and esp.env.aviso_bif is not None:
                avisar_bifurcacion(esp.env.aviso_bif)
            while not _avisos.empty():
                lado = _avisos.get()
                conductor.avisar(rama_elegida if lado is None else lado)
            fin = None
            while not _teclado.empty():
                tecla = _teclado.get().strip().lower()
                if tecla == "i": fin = aplicar("izq") or fin; conductor.avisar(1)
                elif tecla == "d": fin = aplicar("der") or fin; conductor.avisar(-1)
                elif tecla == "b": conductor.avisar(rama_elegida)
                elif tecla == "v": fin = aplicar("velocidad") or fin
                elif tecla in ("v1", "v2"): fin = aplicar(tecla) or fin
                elif tecla == "ri": rama_elegida = 1
                elif tecla == "rd": rama_elegida = -1
                elif tecla == "p": fin = aplicar("parar") or fin
            if fin:
                motivo = fin; break

            # 4) colores: al ENTRAR a un segmento rojo, verde, azul o AMARILLO (bifurcación)
            color = esp.color
            nombre_c = nombre_color(color)
            # solo con el carro SOBRE la cinta y avanzando: las marcas están al lado de la cinta, en tramos
            # donde el carro va siguiéndola. Fuera de la pista (retrocediendo, perdido) el sensor de color ve
            # el piso, mesas o sombras y daba colores falsos (29/11/2026: rojo donde no había marca).
            # el AMARILLO (bifurcación) cuenta siempre: no se puede saltar esa marca (y es difícil confundirlo)
            en_cinta = color == AMARILLO or (ACTIONS[accion][0] > 0 and not perc.is_lost)
            # el amarillo cuenta aunque ya estuviera viéndolo (pudo aparecer justo en una reversa): el
            # enfriamiento evita que se repita
            if (color in (ROJO, VERDE, AZUL, AMARILLO) and (color != color_antes or color == AMARILLO) and forzada is None
                    and en_cinta and not conductor.activo and t >= ignorar_hasta.get(nombre_c, -1e9)):
                cuentas[nombre_c] += 1
                contadores = (cuentas["ROJO"], cuentas["VERDE"], cuentas["AZUL"])
                que = CC.ACCION_AMARILLO if color == AMARILLO else CC.ACCION_COLOR.get(nombre_c, "nada")
                evento = f"{nombre_c}:{que}"
                if que == "elegir_rama":
                    # marca de bifurcación: frenar y preguntar la rama; al responder empieza la maniobra
                    act.parar()
                    if hasattr(interfaz, "preguntar_rama"):
                        respuesta = interfaz.preguntar_rama(contadores, rama_elegida)
                    else:
                        respuesta = interfaz.preguntar(nombre_c, contadores)
                    if respuesta not in ("izq", "der", "parar"):
                        respuesta = "rama"            # cualquier otra cosa: la rama ya elegida
                    evento += f"->{respuesta}"
                elif que == "preguntar":
                    act.parar()
                    respuesta = interfaz.preguntar(nombre_c, contadores)
                    evento += f"->{respuesta}"
                else:
                    respuesta = RESPUESTA_DE_ACCION.get(que, que)
                if estado is not None:
                    estado["evento"] = f"Nuevo segmento {nombre_c} -> {que}" + (
                        f" -> {respuesta}" if que in ("preguntar", "elegir_rama") else "")
                fin = aplicar(respuesta) if respuesta not in ("nada", "seguir") else None
                if fin:
                    motivo = fin; break
                # enfriamiento: este color se ignora desde que TERMINA la acción
                fin_accion = forzada_hasta if forzada is not None else reloj()
                ignorar_hasta[nombre_c] = fin_accion + CC.ENFRIAR_SEG.get(nombre_c, 4.0)
                sin_linea_desde = None
            color_antes = color

            # 5) paros de seguridad
            if perc.is_lost and forzada is None:
                if sin_linea_desde is None:
                    sin_linea_desde = t
                if t - sin_linea_desde > C.PARO_SIN_LINEA_SEG:
                    motivo = f"{C.PARO_SIN_LINEA_SEG} s sin ver la línea"; break
            else:
                sin_linea_desde = None
            if t > C.TIEMPO_MAX_SEG:
                motivo = f"se acabó el tiempo ({C.TIEMPO_MAX_SEG} s)"; break
            if a.simulado and pasos >= C.PASOS_MAX:
                motivo = "se acabó el tiempo (simulador)"; break
    except KeyboardInterrupt:
        pass
    finally:
        esp_actual = None
        act.cerrar()
        esp.cerrar()
        log.close()

    dur = pasos * C.DT if a.simulado else time.time() - t0
    r_, v_, a_ = cuentas["ROJO"], cuentas["VERDE"], cuentas["AZUL"]
    lineas = [f"Parado: {motivo}.",
              f"{pasos} pasos ({dur:.1f} s), {reversa / max(1, pasos):.1%} en reversa.",
              f"Segmentos de color: rojo {r_}, verde {v_}, azul {a_}, amarillo (bifurcaciones) "
              f"{cuentas['AMARILLO']}."]
    if a.simulado and esp.env.tr.bifs:
        bien = sum(l == t for l, t in zip(esp.env.bif_lado, esp.env.bif_tomada))
        lineas.append(f"Bifurcaciones: tomó la rama pedida en {bien} de {len(esp.env.tr.bifs)}.")
    lineas.append(f"Registro guardado en {ruta_log}")
    try:
        escribir_resumen(ruta_log, a, lineas, eventos, cuenta_acciones, cal, esp)
    except Exception as e:                        # el resumen nunca debe tumbar la corrida
        print(f"(no se pudo escribir el resumen: {e})")
    print("\n\n" + "\n".join(lineas))
    if estado is not None:
        estado.update(corriendo=False, fin="\n".join(lineas))
    return motivo


def accion_reversa_siguiendo(perc):
    """Acción 'retroceder' de un color: atrás girando para que los sensores sigan sobre la cinta
    (atrás, girar las ruedas al lado CONTRARIO de la cinta lleva la nariz hacia ella). Si no la ve,
    hacia el último lado donde la vio. Probado en probar_acciones_color.py."""
    if perc.is_lost:
        g = -perc.side
    elif abs(perc.e) > 0.2:
        g = -1 if perc.e > 0 else 1
    else:
        g = 0
    return ACTIONS.index((-1, g))


def escribir_resumen(ruta_log, a, lineas, eventos, cuenta_acciones, cal, esp):
    """Junto al .csv de cada corrida deja <nombre>_resumen.txt: cómo terminó, opciones, calibración,
    ajustes del ESP32, cuántas veces hizo cada acción y los eventos (colores, bifurcaciones).
    Es para revisarlo después (Claude lo lee por SSH en ~/carrito/registros)."""
    total = max(1, sum(cuenta_acciones.values()))
    ajustes = {}
    for m in list(getattr(esp, "mensajes", [])):
        partes = m.split(",")
        if m.startswith("A,") and len(partes) >= 3:
            ajustes[partes[1]] = partes[2]
    datos_cal = getattr(cal, "datos", {})
    texto = ["RESUMEN DE LA CORRIDA", "=" * 40, *lineas, "",
             f"Conductor: {a.modo} | bifurcación: {a.bifurcacion} | rama por defecto: {a.rama}"
             + (" | SIMULADOR" if a.simulado else "") + (" | SIN MOTORES" if a.sin_motores else ""),
             f"Calibración de la cinta: {datos_cal}",
             f"Ajustes del ESP32: {ajustes if ajustes else '(no llegaron)'}",
             "", "Acciones (pasos y % del total):"]
    for nombre, n in sorted(cuenta_acciones.items(), key=lambda x: -x[1]):
        texto.append(f"  {nombre:16s} {n:5d}  {100 * n / total:5.1f} %")
    texto += ["", f"Eventos ({len(eventos)}):"] + [f"  t {t:7.2f} s  {e}" for t, e in eventos]
    with open(ruta_log.replace(".csv", "_resumen.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(texto) + "\n")


if __name__ == "__main__":
    main()
