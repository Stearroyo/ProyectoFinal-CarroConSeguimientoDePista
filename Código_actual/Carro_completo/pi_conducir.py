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
from collections import deque
import argparse
import csv
import os
import queue
import sys
import threading
import time

import config_carro as C
import config_colores as CC
from luz import AdaptadorLuz
from comun import (ACTIONS, CONDUCTORES, NOMBRES, VERSION_ESTADO, ConductorConBifurcacion,
                   Percepcion, conductor_tabla)
from interfaz import InterfazAuto, InterfazTerminal
from pi_hardware import AMARILLO, Calibracion, abrir_esp, crear_actuador, nombre_color
from bifurcacion_decidida import M_ADELANTE, M_ATRAS
from retroceso_camino import HISTORIAL_MAX, RetrocesoCamino

ROJO, VERDE, AZUL = 2, 3, 4
LECTURAS_COLOR = 2          # lecturas seguidas del mismo color para contarlo
BLANCO_ENTRE = 3            # lecturas de blanco (salir de la marca) antes de contar otro color
MARCA_SALIDA = 2            # lecturas fuera de la marca para decidir su color (el sensor ya salió)
MARCA_MAX = 6               # si se queda sobre la marca, decidir con estas lecturas (0,3 s) sin esperar a salir
MARCA_CLARA = 3             # marca clara: un color con esta ventaja sobre los demás se decide sin esperar a salir
COLOR_DIST_MIN = 0.10       # m netos que hay que avanzar desde la marca anterior para contar un color DISTINTO
COLOR_DIST_PASOS = 160      # ... solo durante estos pasos (8 s) después de contarla: en tramos largos la odometría
                            # por pasos se descuadra (corridas del 30/11 con 160-230 s entre marcas)


class ContadorColores:
    """Regla de colores pedida por el usuario (30/11/2026, NO CAMBIARLA): un color se cuenta SIEMPRE (avanzando,
    en reversa, perdido o en una maniobra) y el mismo color NO se vuelve a contar hasta que se cuente uno distinto.

    (01/12/2026, corrida 08:54) se decide por MARCA completa, no por lectura: al entrar a la marca amarilla el
    sensor leyó 2 veces ROJO en el borde y después AMARILLO; esos 2 rojos se contaron como "otro color" y el
    amarillo volvió a contar (otra pregunta de rama en plena maniobra). Ahora las lecturas de color seguidas (con
    huecos de menos de BLANCO_ENTRE lecturas de blanco/negro) forman UNA marca, y su color es el que más se leyó
    (al menos LECTURAS_COLOR veces). Se decide al salir de la marca (MARCA_SALIDA lecturas fuera) o, si el carro
    se queda encima, a las MARCA_MAX lecturas; si la marca es clara (un color MARCA_CLARA lecturas por encima de
    los demás) se decide en ese momento, para no atrasar las maniobras entrenadas. Una marca se cuenta una vez. En empate gana el último contado
    (no se cuenta): es preferible a contar de más.

    (01/12/2026, corrida #8) junto a la V, retrocediendo perdido, el sensor leyó 3 veces VERDE (no hay marca verde
    ahí): se contó como "otro color" y el amarillo volvió a contar (bucle de preguntas de rama). Ahora un color
    DISTINTO al último contado solo cuenta si el carro avanzó al menos COLOR_DIST_MIN metros NETOS (adelante menos
    atrás, odometría por pasos) desde que se contó el anterior: las marcas reales están separadas decenas de cm y
    las lecturas falsas salen en las idas y vueltas sobre el mismo lugar (el verde falso estaba 25 cm DETRÁS del
    amarillo). Solo durante COLOR_DIST_PASOS pasos. La regla de la usuaria no cambia.
    """

    def __init__(self):
        self.ultimo_contado = None
        self.marca = {}            # color -> lecturas en la marca actual
        self.decidida = False
        self.n_fuera = BLANCO_ENTRE
        self.recorrido = COLOR_DIST_MIN           # m netos desde el último color contado (al empezar: cualquiera vale)
        self.bloqueados = 0                       # colores distintos ignorados por no haber avanzado lo suficiente
        self.pasos = COLOR_DIST_PASOS             # pasos desde el último color contado

    def leer(self, color, avance=0.0):
        """Una lectura del sensor de color. `avance`: m que se movió el carro en este paso (adelante +, atrás -).
        Devuelve el color a contar (y lo da por contado) o None."""
        self.recorrido += avance; self.pasos += 1
        if color in (ROJO, VERDE, AZUL, AMARILLO):
            if self.n_fuera >= BLANCO_ENTRE:          # salió de la anterior: marca nueva
                self.marca = {}; self.decidida = False
            self.marca[color] = self.marca.get(color, 0) + 1
            self.n_fuera = 0
        else:
            self.n_fuera += 1
        if self.decidida or not self.marca:
            return None
        orden = sorted(self.marca.values(), reverse=True) + [0]
        clara = orden[0] - orden[1] >= MARCA_CLARA    # p. ej. 3 amarillos y nada más: como antes, sin esperar
        if not clara and self.n_fuera < MARCA_SALIDA and sum(self.marca.values()) < MARCA_MAX:
            return None                               # todavía sobre la marca y con lecturas mezcladas
        self.decidida = True
        mejor = max(self.marca.values())
        if mejor < LECTURAS_COLOR:
            return None                               # lecturas sueltas: ruido
        candidatos = [c for c, n in self.marca.items() if n == mejor]
        if self.ultimo_contado in candidatos:
            return None                               # es (o empata con) el mismo color: no se cuenta
        color = candidatos[0]
        if self.ultimo_contado is not None and self.recorrido < COLOR_DIST_MIN and self.pasos < COLOR_DIST_PASOS:
            self.bloqueados += 1
            return None                               # no avanzó desde la marca anterior: lectura falsa
        self.ultimo_contado = color; self.recorrido = 0.0; self.pasos = 0
        return color
# carro PEGADO (30/11/2026): sobre la cinta, mandando moverse, y las lecturas crudas no cambian en PEGADO_PASOS
# pasos -> el motor se frenó (fricción con las ruedas giradas) y el ESP32 solo da el impulso de arranque al
# cambiar de sentido. Se frena 1 paso para que la siguiente orden vuelva a dar el impulso. En los registros del
# 30/11 solo se activa en los momentos en que el carro estaba quieto 1-2,5 s.
PEGADO_PASOS = 8
PEGADO_MEDIAS = (0.15, 0.85)  # un sensor "a medias" sobre la cinta (lectura normalizada con la calibración)
PEGADO_CRUDO = 50           # variación máxima de la lectura cruda (0-4095) para decir "no se movió"
# si se vuelve a pegar antes de PEGADO_REPITE pasos (2 s): EMPUJE_PASOS pasos en el sentido CONTRARIO (para
# soltarse) y después sigue con lo que estaba haciendo (con un impulso nuevo al cambiar de sentido)
PEGADO_REPITE = 40
EMPUJE_PASOS = 3
# velocidad 2 (la del rojo) SOLO en recta: se manda V,2 cuando lleva V2_PASOS pasos siguiendo la cinta derecho y
# centrado (|error| < V2_ERROR); en cuanto se desvía, la pierde o hay maniobra, V,1. (30/11/2026: con el rojo justo
# antes de una curva llegaba a PWM 175, se pasaba de largo y se perdía)
V2_PASOS = 6
V2_ERROR = 0.15            # (01/12/2026: 0,25 -> 0,15) en velocidad 2 se pasaba de las curvas: baja antes
# (02/12/2026, pedido de la usuaria: "que el cambio de velocidad sea más evidente") En las corridas #70-#74 la velocidad
# 2 NUNCA se aplicó: el carro no llegaba a V2_PASOS pasos rectos seguidos (máx. 2-4 por el zigzag), y el ESP32 solo usa
# v2 con las ruedas RECTAS. V2_TODO_AVANCE = True: mientras dure la velocidad 2, la Pi sube TEMPORALMENTE el ajuste v1 del
# ESP32 al valor de v2 (todo avance, recto o girando, va a esa velocidad) y al terminar lo devuelve. Por si la corrida se
# corta a la mitad, el v1 original queda en registros/v1_normal.txt y se restaura al empezar la siguiente corrida.
# False = como antes (solo en rectas).
V2_TODO_AVANCE = True
ARCHIVO_V1_NORMAL = os.path.join(C.CARPETA_REGISTROS, "v1_normal.txt")


def _ajuste_esp(esp, clave):
    """Último valor del ajuste `clave` que respondió el ESP32 (A,<clave>,<valor>,...), o None."""
    for m in reversed(list(getattr(esp, "mensajes", []))):
        partes = m.split(",")
        if len(partes) >= 3 and partes[0] == "A" and partes[1] == clave:
            try:
                return int(partes[2])
            except ValueError:
                return None
    return None


def restaurar_v1(esp):
    """Si una corrida anterior quedó con el v1 subido (se cortó en plena velocidad 2), lo devuelve."""
    try:
        with open(ARCHIVO_V1_NORMAL) as f:
            v1 = int(f.read().strip())
    except (OSError, ValueError):
        return None
    esp.enviar_texto(f"A,v1,{v1}")
    try:
        os.remove(ARCHIVO_V1_NORMAL)
    except OSError:
        pass
    return v1


V2_FRENO = 0               # pasos de freno al bajar de la 2 a la 1 (apagado: al volver a arrancar el ESP32 da el impulso
                           # de arranque, PWM 170 > la velocidad 2, y anula el freno)
RETRO_PERDIDA = 24          # acción retroceder (verde): pasos sin cinta antes de terminarla (1,2 s; antes 8:
                            # el 01/12 el verde llegó con el carro ya pasado de la cinta y cortaba la reversa a
                            # los 0,4 s, cuando la volvía a ver a los 0,8 s)
# (01/12/2026, desktop v14) acción del verde: "camino" = retroceso_camino.RetrocesoCamino (3 s de reversa SEGUIDOS
# deshaciendo las últimas acciones ejecutadas; pedido de la usuaria tras las corridas #13 y #18, que retrocedían en
# pedazos) o "retroceso" = RetrocesoVerde (sigue la cinta y vuelve al último negro si la pasa; la de antes)
VERDE_MODO = "camino"      # v15 (laptop, pedido de la usuaria: 3 s SEGUIDOS). Antes "retroceso". Nota del desktop: "camino" cumple los 3 s seguidos pero completa 1-2,5 pts menos en el sim (pruebas_verde/RESUMEN.md)
ESPERA_REINICIO_SEG = 1.0  # si el ESP32 deja de mandar lecturas, esperar esto más a que vuelva (se reinicia en ~1 s)
RESPUESTA_DE_ACCION = {"rama_izq": "izq", "rama_der": "der", "rama_elegida": "rama",
                       "cambiar_velocidad": "velocidad"}


def cargar_conductor(modo, ruta_tabla):
    if modo == "predictivo":
        from conductor_predictivo import crear
        extra = dict(inercia=0) if getattr(C, "ESPERA_GIRO", 0) else {}   # el giro previo reemplaza la inercia
        return crear("predictivo", busqueda=C.BUSQUEDA_PI, **extra), VERSION_ESTADO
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
    # (30/11/2026) lectura que se ajusta sola a los cambios de luz (luz.py); AJUSTE_LUZ = False en config_carro.py
    # para usar la calibración fija de siempre
    luz = AdaptadorLuz(cal.datos) if getattr(C, "AJUSTE_LUZ", True) else cal
    act = crear_actuador(esp)
    global esp_actual
    esp_actual = None if a.simulado else esp
    if not a.simulado:
        restaurar_v1(esp)                         # (02/12) por si la corrida anterior se cortó en la velocidad 2
        esp.enviar_texto("A,L")                   # los ajustes del ESP32 quedan en el resumen de la corrida
    if interfaz is None:
        if a.simulado and a.colores_sim:
            interfaz = InterfazAuto(lambda color, cont: "izq" if (esp.lado_pedido or 1) > 0 else "der")
        else:
            interfaz = InterfazTerminal(_teclado)
            if not a.simulado:
                escuchar_teclado()

    os.makedirs(C.CARPETA_REGISTROS, exist_ok=True)
    # (01/12/2026, pedido) número de corrida: para decir "la 18 salió mal, la 19 perfecta" y entrenar con eso
    numero = None if a.simulado else siguiente_numero_corrida()
    nombre = (f"{time.strftime('%Y%m%d_%H%M%S')}{'' if numero is None else f'_corrida{numero:03d}'}"
              f"_{a.modo}{'_sim' if a.simulado else ''}.csv")
    if estado is not None and numero is not None:
        estado["corrida"] = numero; estado["evento"] = f"Corrida #{numero} iniciada"
    ruta_log = os.path.join(C.CARPETA_REGISTROS, nombre)
    log = open(ruta_log, "w", newline="")
    w = csv.writer(log)
    w.writerow(["t", "crudo_izq", "crudo_der", "izq", "der", "error", "perdida", "lado", "estado", "accion",
                "nombre", "bifurcacion", "color", "evento"])

    perc = Percepcion(version)
    pasos = 0; reversa = 0; sin_linea_desde = None; motivo = "Ctrl+C"
    rama_elegida = 1 if a.rama == "izq" else -1
    velocidad = 1
    velocidad_hasta = None                        # la velocidad 2 dura CC.CAMBIO_VELOCIDAD_SEG
    v1_temporal = None                            # V2_TODO_AVANCE: el v1 original mientras está subido
    eventos = []                                  # (t, texto) para el resumen
    cuenta_acciones = {}
    forzada = None; forzada_hasta = 0.0           # acción forzada por un color (frenar / retroceder)
    color_antes = esp.color; evento = ""
    ignorar_hasta = {}                            # color -> hasta cuándo se ignora (enfriamiento)
    cuentas = {"ROJO": 0, "VERDE": 0, "AZUL": 0, "AMARILLO": 0}   # segmentos de esta corrida
    contador_colores = ContadorColores()          # regla de colores (ver la clase)
    hist_crudo = deque(maxlen=PEGADO_PASOS); espera_destrabe = 0   # detector de carro pegado
    pre_giro = 0; d_ant = 0; g_ant = 0           # girar antes de cambiar de sentido (ESPERA_GIRO)
    empuje = 0; dir_empuje = 0; ultimo_pegado = -10 ** 6   # empujón al otro sentido si se vuelve a pegar
    pendiente = False                             # tras la pausa del giro, ejecutar la acción decidida
    retro = None; retro_lenta = False             # acción retroceder (verde): RetrocesoCamino o RetrocesoVerde
    retro_rapida = False                          # (01/12, corrida #26) se pegó en el verde: terminar a la velocidad normal
    hist_acciones = deque(maxlen=HISTORIAL_MAX)   # últimas acciones EJECUTADAS (d, g, lenta), sin pausas ni frenos
    freno_v2 = 0                                  # pasos de freno pendientes al salir de la velocidad 2
    n_reinicios_esp = 0                           # veces que el ESP32 dejó de mandar lecturas y volvió
    v2_activa = False; n_recto_v2 = 0             # velocidad 2 solo en recta
    n_mismo_color = 0                             # lecturas seguidas del color actual
    n_blanco = BLANCO_ENTRE                       # lecturas de blanco desde el último color contado
    if hasattr(esp, "reiniciar_contadores"):
        esp.reiniciar_contadores()                # el conteo empieza en 0 en cada corrida
    if not a.simulado:
        print(f"Modo '{a.modo}'{' SIN MOTORES' if a.sin_motores else ''}. Arranca en 3 s... (Ctrl+C para parar)")
        time.sleep(3)
    # (01/12/2026, corrida #11) reloj MONÓTONO: la Pi no tiene reloj propio y al sincronizar la hora por internet
    # la hora del sistema saltó 33 min en plena corrida -> "12 s sin ver la línea" falso y se detuvo.
    t0 = time.monotonic()

    def reloj():
        return (pasos * C.DT) if a.simulado else (time.monotonic() - t0)

    def aplicar(respuesta):
        """Hace lo que se decidió (por config_colores.py, la interfaz o el teclado).
        Devuelve un motivo si hay que terminar la corrida."""
        nonlocal rama_elegida, velocidad, forzada, forzada_hasta, v2_activa, n_recto_v2, retro, retro_rapida, velocidad_hasta
        nonlocal v1_temporal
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
            retro = (RetrocesoCamino(list(hist_acciones)) if VERDE_MODO == "camino" else RetrocesoVerde())
            retro_rapida = False
            if VERDE_MODO == "camino":
                eventos.append((round(t, 2), f"retroceder por el camino: plan de {len(retro.plan)} pasos en reversa"))
        elif respuesta in ("velocidad", "v1", "v2"):
            velocidad = (3 - velocidad) if respuesta == "velocidad" else int(respuesta[1])
            esp.velocidad(1); v2_activa = False; n_recto_v2 = 0   # la 2 la pone el ciclo, solo en recta
            seg2 = getattr(CC, "CAMBIO_VELOCIDAD_SEG", 0)
            velocidad_hasta = (t + seg2) if (velocidad == 2 and seg2 > 0) else None
            if V2_TODO_AVANCE and not a.simulado:
                if velocidad == 2 and v1_temporal is None:
                    v1n, v2n = _ajuste_esp(esp, "v1"), _ajuste_esp(esp, "v2")
                    if v1n is not None and v2n is not None and v2n != v1n:
                        try:
                            with open(ARCHIVO_V1_NORMAL, "w") as f:
                                f.write(str(v1n))
                        except OSError:
                            pass
                        esp.enviar_texto(f"A,v1,{v2n}"); v1_temporal = v1n
                        eventos.append((round(t, 2), f"velocidad 2: todo avance a PWM {v2n} (v1 normal {v1n})"))
                    else:
                        eventos.append((round(t, 2), f"velocidad 2: sin efecto (v1 {v1n}, v2 {v2n})"))
                elif velocidad == 1 and v1_temporal is not None:
                    esp.enviar_texto(f"A,v1,{v1_temporal}"); v1_temporal = None
                    try:
                        os.remove(ARCHIVO_V1_NORMAL)
                    except OSError:
                        pass
            print(f"\n  velocidad {velocidad}" + ("  (OJO: la tabla se entrenó con la velocidad 1)"
                                                  if velocidad == 2 and a.modo == "tabla" else ""))
        elif respuesta == "parar":
            return "se pidió parar"
        return None

    try:
        crudo = esp.esperar_lectura()
        if crudo is None:
            raise RuntimeError("No llegan lecturas del ESP.")
        perc.reiniciar(*luz.normalizar(crudo))
        while True:
            t = reloj()
            if velocidad == 2 and velocidad_hasta is not None and t >= velocidad_hasta:   # (02/12) vuelve sola a la 1
                velocidad = 1; velocidad_hasta = None
                if v1_temporal is not None:               # V2_TODO_AVANCE: devolver el v1 original
                    esp.enviar_texto(f"A,v1,{v1_temporal}"); v1_temporal = None
                    try:
                        os.remove(ARCHIVO_V1_NORMAL)
                    except OSError:
                        pass
                if v2_activa:
                    esp.velocidad(1)
                v2_activa = False; n_recto_v2 = 0
                eventos.append((round(t, 2), f"velocidad 1 otra vez ({CC.CAMBIO_VELOCIDAD_SEG:g} s después del cambio)"))
            # 1) elegir y ejecutar la acción para este estado
            lenta = False
            if forzada == "frenar" and t < forzada_hasta:
                accion = ACTIONS.index((1, 0)); parar_ahora = True
            elif forzada == "retroceder" and retro is not None:
                # retroceder siguiendo la cinta, más lento; si la pasa, vuelve al último negro (RetrocesoVerde)
                parar_ahora = False
                if not pre_giro and not empuje and not pendiente:   # en las pausas no se decide
                    intentos = retro.intentos
                    r = retro.paso(perc, pasos, tiempo_acabado=t >= forzada_hasta)
                    if r is None:
                        if hasattr(retro, "al_terminar"):    # (v15) RetrocesoCamino: reinicia el conductor
                            retro.al_terminar(conductor, perc)
                        if perc.is_lost:
                            eventos.append((round(t, 2), "retroceder: terminó sin ver la cinta, sigue el conductor"))
                        retro = None; forzada = None; retro_lenta = False
                        accion = conductor(perc)
                    else:
                        accion, retro_lenta, extra = r
                        if extra:
                            forzada_hasta += C.DT            # los pasos de regreso no cuentan en los 3 s
                        if retro.intentos != intentos:
                            eventos.append((round(t, 2), "retroceder: pasó la cinta, vuelve al último negro"))
                # (01/12, corrida #26) seguro: la acción del verde nunca dura más de RETRO_TOPE_SEG después de su tiempo
                # (con el motor trabado quedaba esperando un empujón que no se ejecutaba: bloqueo infinito)
                if retro is not None and t > forzada_hasta + RETRO_TOPE_SEG:
                    eventos.append((round(t, 2), "retroceder: se terminó por tiempo (seguro)"))
                    retro = None; forzada = None; retro_lenta = False; empuje = 0
                lenta = retro_lenta and retro is not None and not retro_rapida
            else:
                forzada = None; parar_ahora = False; retro = None
                if not pre_giro and not empuje and not pendiente:   # mientras gira o se suelta, espera
                    accion = conductor(perc)
            hist_crudo.append(crudo)
            if parar_ahora:
                hist_crudo.clear()
            destrabar = freno_v2 > 0           # al salir de la velocidad 2: frenar un instante (V2_FRENO)
            freno_v2 = max(0, freno_v2 - 1)
            if espera_destrabe:
                espera_destrabe -= 1
            elif len(hist_crudo) == PEGADO_PASOS:
                li = [c[0] for c in hist_crudo]; ld = [c[1] for c in hist_crudo]
                # al menos un sensor A MEDIAS sobre la cinta (400-3500): ahí cualquier movimiento cambia la lectura.
                # Con los dos completamente sobre la cinta la lectura llega al tope y no cambia aunque avance.
                # (01/12, corrida #32) "a medias" según la CALIBRACIÓN (0,15-0,85), no con números fijos (400-3500): tras
                # recalibrar, el sensor izquierdo da ~3000 sobre negro total y en una recta centrada (lecturas fijas) el
                # detector creía que estaba trabado: frenaba y retrocedía 3 pasos ("se queda pegado").
                nm = cal.normalizar((sum(li) / len(li), sum(ld) / len(ld)))
                a_medias = any(PEGADO_MEDIAS[0] < x < PEGADO_MEDIAS[1] for x in nm)
                if a_medias and max(li) - min(li) < PEGADO_CRUDO and max(ld) - min(ld) < PEGADO_CRUDO:
                    espera_destrabe = 10; hist_crudo.clear()
                    if pasos - ultimo_pegado < PEGADO_REPITE and d_ant != 0:
                        empuje = EMPUJE_PASOS; dir_empuje = -d_ant; pre_giro = 0
                        eventos.append((round(t, 2), f"PEGADO otra vez: {EMPUJE_PASOS} pasos al otro sentido"))
                    else:
                        destrabar = True
                        eventos.append((round(t, 2), "PEGADO: frenar 1 paso para volver a dar impulso"))
                    ultimo_pegado = pasos
                    if retro is not None and not retro_rapida:
                        retro_rapida = True             # la reversa lenta (rl) se trabó: seguir con la normal (vr)
                        eventos.append((round(t, 2), "retroceder: se pegó con la reversa lenta, sigue a la velocidad normal"))
            s = perc.estado()
            # girar ANTES de cambiar de sentido: frenar con las ruedas ya hacia el lado nuevo (ver ESPERA_GIRO)
            d_n, g_n = ACTIONS[accion]
            girando_quieto = False
            if (pre_giro or pendiente) and (parar_ahora or destrabar):
                pre_giro = 0; pendiente = False       # hay otra orden (frenar, destrabar): no esperar
            # (22:00, pedido "maniobras menos bruscas, que le dé tiempo de pensar") la pausa va en TODO cambio de
            # sentido adelante <-> atrás, aunque las ruedas no cambien de lado
            # (también al empezar la reversa del verde: antes arrancaba de golpe, sin girar primero)
            elif (not pre_giro and not pendiente and getattr(C, "ESPERA_GIRO", 0)
                  and not (parar_ahora or destrabar) and d_ant != 0 and d_n != d_ant):
                pre_giro = C.ESPERA_GIRO
            if a.sin_motores or parar_ahora or destrabar:
                act.parar(); d_ant, g_ant = 0, 0
            elif empuje:                              # (01/12, corrida #26) ANTES que la reversa lenta del verde
                act.mover(dir_empuje, g_ant); empuje -= 1; girando_quieto = "empuje"; hist_crudo.clear()
                hist_acciones.append((dir_empuje, g_ant, False))
                if not empuje:
                    d_ant = dir_empuje                # la siguiente orden cambia de sentido: impulso nuevo
            elif lenta and hasattr(act, "reversa_lenta") and not pre_giro:
                act.reversa_lenta(g_n); d_ant, g_ant = -1, g_n; pendiente = False
                hist_acciones.append((-1, g_n, True))
            elif pre_giro:
                act.mover(0, g_n); pre_giro -= 1; girando_quieto = True; hist_crudo.clear()
                g_ant = g_n                           # las ruedas ya van hacia el lado nuevo
                if not pre_giro:
                    pendiente = True                  # el siguiente paso EJECUTA lo que decidió el conductor
            else:
                # (21:33) sin esto, tras la pausa el conductor creía que ya había avanzado 1 paso y volvía a la
                # reversa sin avanzar nunca: encadenaba reversa-pausa-reversa y se devolvía
                act.accion(accion); d_ant, g_ant = d_n, g_n; pendiente = False
                if d_n != 0:
                    hist_acciones.append((d_n, g_n, False))   # para la reversa del verde por el camino
            # velocidad 2 solo en recta y centrado
            if velocidad == 2 and not (V2_TODO_AVANCE and v1_temporal is not None):
                base_c = getattr(conductor, "base", conductor)
                recto = (not perc.is_lost and abs(perc.e) < V2_ERROR and not girando_quieto and not parar_ahora
                         and ACTIONS[accion][0] > 0 and getattr(base_c, "modo", "seguir") == "seguir"
                         and not getattr(conductor, "activo", False))
                n_recto_v2 = n_recto_v2 + 1 if recto else 0
                quiere2 = n_recto_v2 >= V2_PASOS
                if quiere2 != v2_activa:
                    esp.velocidad(2 if quiere2 else 1); v2_activa = quiere2
                    if not quiere2 and not perc.is_lost and not parar_ahora:
                        freno_v2 = V2_FRENO          # empieza la curva a velocidad 2: frenar antes de corregir
            nombre_accion = ("frenado" if parar_ahora else (("empuje" if girando_quieto == "empuje" else "girando-quieto") if girando_quieto
                                                            else NOMBRES[accion]))
            cuenta_acciones[nombre_accion] = cuenta_acciones.get(nombre_accion, 0) + 1
            if evento:
                eventos.append((round(t, 2), evento))
            w.writerow([round(t, 3), *crudo, round(perc.l, 3), round(perc.r, 3), round(perc.e, 3),
                        int(perc.is_lost), perc.side, s, accion, nombre_accion,
                        conductor.lado if conductor.activo else 0, nombre_color(esp.color), evento])
            evento = ""
            pasos += 1; reversa += (ACTIONS[accion][0] < 0) and not parar_ahora
            if estado is not None:
                estado.update(t=t, izq=perc.l, der=perc.r, error=perc.e, perdida=perc.is_lost,
                              accion=nombre_accion,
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
            if crudo is None and (not a.simulado or getattr(esp, "prueba_reinicio", False)):
                # (01/12/2026, corrida 08:44) el ESP32 se reinicia a veces en un pico de corriente (arrancar con
                # las ruedas giradas): ~1 s sin lecturas y vuelve con los motores frenados y la velocidad 1.
                # En vez de parar la corrida, esperar a que vuelva y seguir; los colores los cuenta la Pi.
                # Esa vez NO se reinició: se quedó colgado. Por eso se le manda el pulso de reinicio (vuelve en ~0,2 s).
                t_corte = reloj()
                if hasattr(esp, "reiniciar_esp"):
                    esp.reiniciar_esp()
                crudo = esp.esperar_lectura(timeout=ESPERA_REINICIO_SEG)
                if crudo is not None:
                    n_reinicios_esp += 1
                    v2_activa = False; n_recto_v2 = 0          # el ESP volvió en velocidad 1: el ciclo pone la 2 si toca
                    eventos.append((round(t_corte, 2), f"ESP32 sin lecturas {reloj() - t_corte + C.SIN_LECTURAS_SEG:.1f} s"
                                                       ": se reinició y sigue la corrida"))
                    if not a.silencio:
                        print("\n  ESP32 sin lecturas un momento: lo reinicié y sigo", flush=True)
            if crudo is None:
                if a.simulado:
                    motivo = "COMPLETÓ la pista" if esp.completo else "se salió de la pista (simulador)"
                else:
                    motivo = f"el ESP dejó de mandar lecturas por {C.SIN_LECTURAS_SEG + ESPERA_REINICIO_SEG:.1f} s (no volvió)"
                break
            lectura_norm = luz.normalizar(crudo)
            if not pre_giro and not empuje and not pendiente:   # en las pausas el conductor no ve pasos
                perc.actualizar(*lectura_norm, accion)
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
            # (30/11/2026, pedido) los colores se cuentan SIEMPRE: avanzando, en reversa, con la cinta perdida o en
            # medio de una maniobra. Un color NO se vuelve a contar si es el mismo que el último que se contó,
            # hasta que se cuente un color distinto (así las idas y vueltas sobre una marca no la cuentan dos
            # veces). Se pide verlo LECTURAS_COLOR lecturas seguidas: los colores falsos (piso, sombras) que se
            # vieron el 29/11 eran de una sola lectura. Y para contar un color nuevo el sensor tiene que haber
            # SALIDO de la marca anterior (BLANCO_ENTRE lecturas de blanco): sobre la marca azul, con el carro
            # detenido, el sensor alternaba azul/verde y habría contado verde-azul-verde... (corrida 14:22).
            # (01/12/2026) ahora se decide por marca completa: ver ContadorColores.
            d_mov = 0 if (parar_ahora or girando_quieto or a.sin_motores) else ACTIONS[accion][0]
            if girando_quieto == "empuje":
                d_mov = dir_empuje
            avance = (M_ADELANTE if d_mov > 0 else -M_ATRAS) if d_mov else 0.0
            bloq = contador_colores.bloqueados
            contar = contador_colores.leer(color, avance)
            if contador_colores.bloqueados != bloq:
                eventos.append((round(t, 2), f"{nombre_c}: ignorado (no avanzó {COLOR_DIST_MIN * 100:.0f} cm desde el color anterior)"))
            if contar is not None:
                color = contar; nombre_c = nombre_color(color)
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
            if C.TIEMPO_MAX_SEG and t > C.TIEMPO_MAX_SEG:
                motivo = f"se acabó el tiempo ({C.TIEMPO_MAX_SEG} s)"; break
            if a.simulado and pasos >= C.PASOS_MAX:
                motivo = "se acabó el tiempo (simulador)"; break
    except KeyboardInterrupt:
        pass
    finally:
        esp_actual = None
        if v1_temporal is not None:                 # V2_TODO_AVANCE: nunca dejar el v1 subido
            try:
                esp.enviar_texto(f"A,v1,{v1_temporal}"); time.sleep(0.1)
                os.remove(ARCHIVO_V1_NORMAL)
            except Exception:
                pass
        act.cerrar()
        esp.cerrar()
        log.close()

    dur = pasos * C.DT if a.simulado else time.monotonic() - t0
    r_, v_, a_ = cuentas["ROJO"], cuentas["VERDE"], cuentas["AZUL"]
    lineas = ([] if numero is None else [f"CORRIDA #{numero}"]) + [f"Parado: {motivo}.",
              f"{pasos} pasos ({dur:.1f} s), {reversa / max(1, pasos):.1%} en reversa.",
              f"Segmentos de color: rojo {r_}, verde {v_}, azul {a_}, amarillo (bifurcaciones) "
              f"{cuentas['AMARILLO']}."]
    if a.simulado and esp.env.tr.bifs:
        bien = sum(l == t for l, t in zip(esp.env.bif_lado, esp.env.bif_tomada))
        lineas.append(f"Bifurcaciones: tomó la rama pedida en {bien} de {len(esp.env.tr.bifs)}.")
    lineas.append(f"Registro guardado en {ruta_log}")
    try:
        escribir_resumen(ruta_log, a, lineas, eventos, cuenta_acciones, cal, esp, luz)
    except Exception as e:                        # el resumen nunca debe tumbar la corrida
        print(f"(no se pudo escribir el resumen: {e})")
    print("\n\n" + "\n".join(lineas))
    if estado is not None:
        estado.update(corriendo=False, fin="\n".join(lineas))
    return motivo


def siguiente_numero_corrida():
    """Número consecutivo de las corridas en el carro (registros/numero_corrida.txt). Va en el nombre del
    registro (..._corrida018_...), en la primera línea del resumen y en la interfaz."""
    ruta = os.path.join(C.CARPETA_REGISTROS, "numero_corrida.txt")
    try:
        n = int(open(ruta).read().strip()) + 1
    except (OSError, ValueError):
        n = 1
    try:
        with open(ruta, "w") as f:
            f.write(str(n))
    except OSError:
        pass
    return n


def accion_reversa_siguiendo(perc, paso=0):
    """Acción 'retroceder' de un color: atrás girando para que los sensores sigan sobre la cinta
    (atrás, girar las ruedas al lado CONTRARIO de la cinta lleva la nariz hacia ella). Si no la ve,
    hacia el último lado donde la vio. Probado en probar_acciones_color.py."""
    # (30/11/2026, corrida 22:15: retrocedía zigzagueando de un sensor al otro y terminaba fuera de la cinta)
    # zona muerta 0,3 y giro en PULSOS (1 de cada 2 pasos): corrige con calma
    if perc.is_lost:
        g = -perc.side
    elif abs(perc.e) > 0.3:
        g = (-1 if perc.e > 0 else 1) if paso % 2 == 0 else 0
    else:
        g = 0
    return ACTIONS.index((-1, g))


VOLVER_EXTRA = 8            # retroceder (verde): pasos de más hacia adelante si al deshacer el camino no la ve (sim: 4 -> 8, 92 %)
VOLVER_INTENTOS = 4         # veces que puede volver a la cinta en una misma acción
RETRO_TOPE_SEG = 4.0        # seguro: la acción del verde termina a más tardar esto después de su tiempo
RETRO_EXTRA_MAX = 60        # pasos de más (3 s) que puede durar la acción por las vueltas a la cinta


class RetrocesoVerde:
    """Acción 'retroceder' del verde que NO se pierde (01/12/2026, corrida 10:33: retrocedió pasando sobre la
    cinta, la dejó ADELANTE y siguió 1,8 s en reversa alejándose).

    Guarda cada paso que da desde la última vez que vio la cinta. Si la pierde DESPUÉS de haberla visto en esta
    reversa, la cinta quedó adelante: DESHACE esos pasos (mismo giro, sentido contrario, en el orden inverso;
    adelante es más rápido, así que menos pasos) y vuelve al último lugar con negro; ahí sigue retrocediendo.
    Los pasos de regreso no cuentan en los 3 s (se alargan, máx. RETRO_EXTRA_MAX). Si nunca la vio (el verde llegó
    con el carro ya pasado de la cinta) la cinta está atrás: retrocede hacia el último lado, máx. RETRO_PERDIDA.
    Al terminar el tiempo con la cinta perdida, también vuelve primero al último negro.
    paso() -> (accion, lenta, extra) o None para terminar: lenta = reversa lenta del ESP32 (rl); extra = 1 si este
    paso no cuenta en los 3 s."""

    def __init__(self, razon=None):
        self.razon = (C.V_REVERSA / C.V) if razon is None else razon   # pasos adelante por paso atrás
        self.camino = []          # (d, g) desde la última vez que vio la cinta
        self.visto = False
        self.plan = []            # pasos para volver al último negro
        self.volviendo = False
        self.n_perdida = 0        # pasos en reversa sin ver la cinta
        self.intentos = 0
        self.extra = 0

    def _armar_regreso(self, lado):
        pasos = [(-d, g) for d, g in reversed(self.camino) if d != 0]
        atras = sum(1 for d, _ in pasos if d > 0)          # pasos que se dieron en reversa
        plan = []; acum = 0.0
        for d, g in pasos:
            if d > 0:                                       # deshacer un paso atrás = una fracción de paso adelante
                acum += self.razon
                while acum >= 1.0:
                    plan.append((d, g)); acum -= 1.0
            else:
                plan.append((d, g))
        if atras and not any(d > 0 for d, _ in plan):
            plan.append((1, pasos[0][1]))
        plan += [(1, lado)] * VOLVER_EXTRA                  # si no aparece justo ahí, un poco más hacia ese lado
        self.plan = plan; self.volviendo = True; self.intentos += 1; self.camino = []

    def paso(self, perc, n, tiempo_acabado=False):
        if not perc.is_lost:
            self.visto = True; self.camino = []; self.plan = []; self.volviendo = False; self.n_perdida = 0
            if tiempo_acabado:
                return None
            a = accion_reversa_siguiendo(perc, n)
            self.camino.append(ACTIONS[a])
            return a, True, 0
        # cinta perdida
        if self.volviendo:
            if not self.plan:
                return None                                 # deshizo el camino y no apareció: que siga el conductor
            d, g = self.plan.pop(0)
            self.extra += 1
            if self.extra > RETRO_EXTRA_MAX:
                return None
            return ACTIONS.index((d, g)), False, 1
        self.n_perdida += 1
        if (self.visto and self.intentos < VOLVER_INTENTOS and self.camino
                and (self.n_perdida >= 2 or tiempo_acabado)):   # 2 lecturas: no por un parpadeo del sensor
            self._armar_regreso(perc.side)                  # la pasó: la cinta quedó adelante
            return self.paso(perc, n, tiempo_acabado)
        if tiempo_acabado:
            return None
        if self.n_perdida > RETRO_PERDIDA:
            return None                                     # nunca la vio: que la busque el conductor
        a = accion_reversa_siguiendo(perc, n)
        self.camino.append(ACTIONS[a])
        return a, True, 0


def escribir_resumen(ruta_log, a, lineas, eventos, cuenta_acciones, cal, esp, luz=None):
    """Junto al .csv de cada corrida deja <nombre>_resumen.txt: cómo terminó, opciones, calibración,
    ajustes del ESP32, cuántas veces hizo cada acción y los eventos (colores, bifurcaciones).
    Es para revisarlo después (se lee por SSH en ~/carrito/registros)."""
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
             f"Ajuste por luz al final (blanco, negro) izq/der: "
             f"{luz.estado() if hasattr(luz, 'estado') else 'apagado'}",
             f"Ajustes del ESP32: {ajustes if ajustes else '(no llegaron)'}",
             "", "Acciones (pasos y % del total):"]
    for nombre, n in sorted(cuenta_acciones.items(), key=lambda x: -x[1]):
        texto.append(f"  {nombre:16s} {n:5d}  {100 * n / total:5.1f} %")
    texto += ["", f"Eventos ({len(eventos)}):"] + [f"  t {t:7.2f} s  {e}" for t, e in eventos]
    with open(ruta_log.replace(".csv", "_resumen.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(texto) + "\n")


if __name__ == "__main__":
    main()
