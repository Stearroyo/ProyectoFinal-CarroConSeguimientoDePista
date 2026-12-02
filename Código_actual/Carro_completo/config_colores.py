# =====================================================================
#  Qué hace el carro al ENTRAR a un segmento de color (lo detecta el TCS3200 en el ESP32).
#  Lo usa pi_conducir.py. Está aparte de config_carro.py para que cambiar esto
#  no obligue a volver a entrenar.
# =====================================================================

# Opciones para cada color:
#   "preguntar"          -> frena y pregunta en la interfaz qué hacer (seguir, parar, rama izq/der,
#                           frenar un rato, retroceder, cambiar velocidad)
#   "nada"               -> sigue sin hacer nada (solo se cuenta)
#   "parar"              -> termina la corrida
#   "frenar"             -> se detiene FRENAR_SEG segundos (10, lo pide el proyecto) y sigue
#   "retroceder"         -> retrocede RETROCEDER_SEG segundos (3) SIGUIENDO la cinta, más lento, y sigue
#                           adelante (en el simulador: recto completa 55 % de las pistas, siguiendo la
#                           cinta 69 %, siguiéndola al 70 % de la velocidad 87 %, igual que sin retroceder)
#   "cambiar_velocidad"  -> alterna velocidad 1 / 2 (la 2 ~ el doble, solo con las ruedas rectas)
#   "cambiar_velocidad"  -> alterna entre la velocidad 1 y la 2
#   "rama_izq"/"rama_der"-> toma esa rama en la bifurcación que viene
#   "rama_elegida"       -> toma la rama que esté elegida en la interfaz (o --rama)
# Lo que se guarda desde la interfaz gráfica (colores_guardados.json) reemplaza estos valores.
ACCION_COLOR = {          # lo que pide el proyecto: una acción distinta para cada color
    "ROJO": "frenar",
    "VERDE": "retroceder",
    "AZUL": "cambiar_velocidad",
}
# DÓNDE VAN LAS MARCAS: el sensor de color NO está sobre la cinta. Está a la DERECHA del carro (unos 5 cm
# por fuera, casi en línea con las llantas) y a 1/3 de la distancia entre ejes desde el eje trasero
# (~6 cm), o sea ~24 cm DETRÁS de los sensores de la cinta (que están a 30 cm del eje trasero).
# Por eso las marcas de color se ponen a la DERECHA de la cinta, en la línea por donde pasa ese sensor.
#
# AMARILLO = marca de BIFURCACIÓN (va siempre antes de cada V). No se configura:
# el carro SIEMPRE frena y pregunta qué rama tomar (izquierda / derecha); al responder empieza la
# maniobra de la bifurcación (sigue BIF_SEG segundos el borde de la cinta del lado elegido).
ACCION_AMARILLO = "elegir_rama"
# Cuando el sensor de color ve el amarillo y el carro frena, los sensores de la cinta ya van ~35 cm más
# adelante (24 cm de separación + lo que recorre mientras confirma el color y frena). La maniobra de la
# bifurcación tiene que empezar ANTES de que la V se abra: poner el INICIO de la marca amarilla unos
# 50 cm antes del punto donde se separan las dos ramas, en un tramo recto, y que mida 10 cm o más de largo.

FRENAR_SEG = 10.0         # lo pide el proyecto
RETROCEDER_SEG = 3.0      # lo pide el proyecto
# (02/12/2026, pedido de la usuaria) "cambiar velocidad" pone la velocidad 2 solo por estos segundos y después vuelve
# sola a la 1. 0 = se queda en la 2 hasta el próximo color que cambie la velocidad (como antes).
CAMBIO_VELOCIDAD_SEG = 3.0

# ENFRIAMIENTO: después de hacer la acción de un color, ese MISMO color se ignora estos segundos (contados
# desde que TERMINA la acción). Al retroceder el sensor vuelve a pasar por la marca y luego la cruza otra
# vez hacia adelante; en la bifurcación, las idas y vueltas también. Mientras dura una acción (frenar,
# retroceder) o la maniobra de la bifurcación no se hace caso a ningún color.
ENFRIAR_SEG = {"AMARILLO": 6.0, "ROJO": 15.0, "VERDE": 8.0, "AZUL": 5.0}   # amarillo: +2 s de la maniobra

# Si la respuesta (o la acción) elige una rama: True = la maniobra de bifurcación empieza
# enseguida (la marca de color está justo antes de la V). False = se guarda y se usa
# cuando llegue el aviso de la bifurcación (cámara, o tecla 'b').
RAMA_AL_RESPONDER = True

# Tiempo mínimo entre dos acciones de color, para no repetir la misma marca.
COLOR_ESPERA_SEG = 1.0


# ---------------------------------------------------------------------
#  Guardar / cargar lo que se elige en la interfaz gráfica
# ---------------------------------------------------------------------
import json as _json
import os as _os

ACCIONES_POSIBLES = ["preguntar", "rama_elegida", "rama_izq", "rama_der", "parar", "frenar",
                     "retroceder", "cambiar_velocidad", "nada"]
_RUTA = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "colores_guardados.json")


def guardar():
    with open(_RUTA, "w", encoding="utf-8") as f:
        _json.dump({"ACCION_COLOR": ACCION_COLOR, "FRENAR_SEG": FRENAR_SEG,
                    "RETROCEDER_SEG": RETROCEDER_SEG}, f, indent=2, ensure_ascii=False)


def _cargar():
    global FRENAR_SEG, RETROCEDER_SEG
    try:
        with open(_RUTA, encoding="utf-8") as f:
            d = _json.load(f)
    except (FileNotFoundError, ValueError):
        return
    for color, accion in d.get("ACCION_COLOR", {}).items():
        if accion in ACCIONES_POSIBLES:
            ACCION_COLOR[color] = accion
    # FRENAR_SEG y RETROCEDER_SEG los fija el proyecto (10 s y 3 s): no se toman del archivo guardado


_cargar()
