# =====================================================================
#  Configuración del carrito. La usan el simulador (PC) y la Raspberry Pi.
#  (MEDIDA) = dato del carro real.  (SUPUESTA) = falta medirlo (Fase 5).
#  Si cambias una medida, vuelve a entrenar.
# =====================================================================

# --- Geometría y movimiento del carro ------------------------------------
L = 0.19                 # (MEDIDA) distancia entre ejes, m
DMAX_GRADOS = 14.3       # (MEDIDA) ángulo máximo de las ruedas: vuelta a la izquierda con 75 cm del centro
                         #   del giro al centro del carro -> 74,4 cm al eje trasero -> atan(0,19 / 0,744).
                         #   A la derecha a veces gira menos (ver VAR_DMAX_DERECHA).
V = 0.38                 # (MEDIDA) adelante con PWM 120: 76,5 cm en 2 s (con PWM 80 no avanza)
V_REVERSA = 0.22         # (MEDIDA) reversa con PWM 120: 45 cm en 2 s
DT = 0.05                # paso de tiempo, s (20 lecturas por segundo)

# Dirección con motor DC (TB6612, canal B): izquierda/derecha lo llevan al tope y
# "centro" lo suelta para que el resorte lo regrese. En el carro gira casi instantáneo:
T_DIRECCION_TOPE = 0.10    # (MEDIDA aprox.) "menos de medio segundo, casi instantáneo"
T_DIRECCION_CENTRO = 0.15  # (SUPUESTA) s para que el resorte lo regrese al centro

# El motor de tracción no cambia de velocidad al instante (inercia): se acerca a la pedida con
# esta constante de tiempo. Con el carro real, las ráfagas cortas adelante/atrás casi no lo mueven.
TAU_MOTOR = 0.2           # (SUPUESTA, por lo visto en el registro del 29/11/2026) s

# --- Sensores (2 x TCRT5000) -----------------------------------------------
SX = 0.30                # (MEDIDA) sensores: distancia adelante del eje trasero, m (11 cm delante del eje delantero)
SY = 0.0075              # (MEDIDA) mitad de la separación entre sensores (1,5 cm de centro a centro)
ANCHO_LINEA = 0.018      # (MEDIDA) ancho de la cinta, m. Centrado, los dos sensores quedan sobre la cinta
SIG = 0.004              # (SUPUESTA) qué tan rápido cae la lectura al salir del borde de la cinta
                         #   (se mide con: python3 pi_calibrar.py barrido)
RUIDO = 0.02             # ruido de cada lectura (desviación estándar, escala 0 a 1)

# --- Pista y fin del intento (simulador) ---------------------------------
DS = 0.005               # separación entre puntos de la pista, m
RADIO_MIN = 0.12         # radio mínimo de las curvas generadas, m
RADIO_MAX = 0.50
ANG_MIN_GRADOS = 60      # cuánto gira cada curva
ANG_MAX_GRADOS = 180
SEGMENTOS = 5            # curvas por pista

# Tipo de pista para entrenar/evaluar (se puede cambiar con --pista):
#   "curvas"   -> arcos de RADIO_MIN a RADIO_MAX (la pista original del plan)
#   "esquinas" -> rectas unidas por esquinas cerradas de 45° y 90° (zigzag, U, escaleras)
#   "foto"     -> como la pista real: vuelta tipo octágono con esquinas de 45°, alguna de 90°,
#                 y bifurcaciones en V que se vuelven a unir
#   "mixta"    -> cada tramo es al azar una curva, una esquina o una bifurcación
TIPO_PISTA = "mixta"
ESQUINAS_GRADOS = (45, 90)   # ángulos de las esquinas
ESQUINA_JITTER_GRADOS = 5    # ± variación del ángulo (las cintas reales no quedan perfectas)
ESQUINA_RADIO_MAX = 0.02     # radio de la esquina: 0 = punta exacta, hasta 2 cm
ESQUINA_TRAMO_MIN = 0.08     # recta entre dos esquinas, m (corta = más difícil:
ESQUINA_TRAMO_MAX = 0.30     #   con 8 cm, dos esquinas de 90° seguidas forman una U muy angosta)
ESQUINAS_POR_PISTA = 8

# Pista "foto" (octágono)
FOTO_LADO_MIN = 0.30         # largo de cada lado, m
FOTO_LADO_MAX = 0.80
FOTO_PROB_90 = 0.2           # probabilidad de que una esquina sea de 90° en vez de 45°

# Bifurcación en V: la cinta se abre en dos ramas, corren paralelas y se vuelven a unir
BIF_ANGULO_GRADOS = 45       # apertura total de la V (cada rama sale a la mitad)
BIF_ANCHO_MIN = 0.10         # separación entre las dos ramas, m
BIF_ANCHO_MAX = 0.20
BIF_LARGO_MIN = 0.15         # largo del tramo paralelo, m
BIF_LARGO_MAX = 0.40
BIF_ANTICIPO = 0.15          # la "cámara" avisa cuando la bifurcación está a esta distancia de los sensores, m
# Pasos que el conductor predictivo sigue ADELANTE buscando la cinta cuando la pierde yendo derecho, en el
# modo Raspberry (pi_conducir.py). El optimizado es 5 (~10 cm), pero en la pista real se pasaba 10-15 cm de
# las intersecciones (29/11/2026). Con 2: en el simulador completa 84 % en vez de 88 %, pero frena antes.
# (30/11/2026) 2 -> 7: el conductor re-entrenado en la copia de la pista real (optimizar_pista_real.py) busca
# 7 pasos adelante antes de retroceder; con 2 retrocedía en plena recta.
BUSQUEDA_PI = 5    # (01/12/2026, entrenamiento realista de la noche) antes 6
BIF_SEG = 2.0                # cuánto dura la maniobra de elegir rama, s

OFF_MAX = 0.12           # distancia máxima permitida entre sensores y línea, m
LOST_MAX = int(6 / DT)   # pasos seguidos sin ver la línea antes de terminar el intento (6 s)
PASOS_MAX = int(150 / DT)  # tiempo máximo de un intento, en pasos (150 s)

# --- Variación para que lo aprendido aguante en el carro real (Fase 8) ----
# Con `py entrenar.py entrenar --aleatorio` cada pista usa valores al azar
# dentro de estos márgenes (fracción del valor nominal).
VAR_V = 0.20             # ±20 % de velocidad (medida con una sola prueba; cambia con la batería)
VAR_DMAX = 0.15          # ±15 % de ángulo de ruedas
VAR_DMAX_DERECHA = 0.30  # a la derecha el tope puede quedar hasta 30 % más corto (el carro gira peor a ese lado)
VAR_L = 0.05             # ±5 % de distancia entre ejes
VAR_SIG = 0.40           # ±40 % de caída del sensor
VAR_T_DIRECCION = 0.5    # ±50 % en los tiempos del motor de dirección
RUIDO_MAX = 0.05         # ruido entre RUIDO y este valor
RETARDO_MAX = 1          # pasos de retraso entre la orden y el movimiento (0 o 1)

# =====================================================================
#  Solo para la Raspberry Pi
# =====================================================================
PUERTO_SERIAL = None     # None = buscar solo (/dev/ttyUSB* o /dev/ttyACM*). Ej: "/dev/ttyUSB0"
BAUDIOS = 115200

# Quién mueve los motores:
#   "esp"  -> la Pi le manda la acción al ESP32 y él maneja el TB6612 (recomendado, es tu montaje)
#   "gpio" -> la Pi maneja un puente H y un servo con sus propios pines (gpiozero)
ACTUADOR = "esp"

# Pines de la Pi (solo si ACTUADOR = "gpio"; numeración BCM)
GPIO_MOTOR_ADELANTE = 17   # IN1 del puente H
GPIO_MOTOR_ATRAS = 27      # IN2 del puente H
GPIO_MOTOR_ENABLE = 22     # ENA (PWM). None si el puente H no tiene enable
GPIO_SERVO = 18
VELOCIDAD_PWM = 0.5        # 0 a 1, potencia del motor (baja y constante)
SERVO_CENTRO_GRADOS = 0    # corrección si con "centro" las ruedas no quedan rectas
SERVO_INVERTIDO = False    # True si "izquierda" gira las ruedas a la derecha

# Seguridad en el carro real
# (30/11/2026, observado en la pista: "primero hace la reversa y después la dirección, se queda pegado") al
# cambiar entre adelante y reversa CON cambio de lado de las ruedas, frenar ESPERA_GIRO pasos con las ruedas ya
# giradas hacia el lado nuevo (la dirección tarda ~0,15 s en llegar al tope) y después arrancar. Reemplaza la
# regla `inercia` del conductor (que dejaba las ruedas 4 pasos del lado viejo). 0 = como antes.
ESPERA_GIRO = 2   # (01/12/2026) el entrenamiento realista: 2 pasos (0,1 s) mejor que 3 y que 5; sin pausa, mucho peor
AJUSTE_LUZ = False         # True = la lectura se ajusta sola a la luz (luz.py). Apagado: en los registros reales
                           # del 30/11 el negro dinámico bajaba sin que cambiara la luz (los sensores siguen el borde)
PARO_SIN_LINEA_SEG = 12.0  # se detiene si pasa este tiempo sin ver la línea (antes 5; 30/11/2026)
TIEMPO_MAX_SEG = 0         # duración máxima de una corrida; 0 = sin límite, se para con "Detener" (30/11/2026)
SIN_LECTURAS_SEG = 0.5     # se detiene si el ESP deja de mandar lecturas

ARCHIVO_CALIBRACION = "calibracion.json"
ARCHIVO_TABLA = "q_tabla.npy"
CARPETA_REGISTROS = "registros"
