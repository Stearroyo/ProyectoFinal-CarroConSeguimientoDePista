"""Hardware del carro para la Raspberry Pi: comunicación con el ESP32,
calibración de sensores y motores.

También trae un `ESPSimulado` que finge ser el ESP usando el simulador, para
probar los programas de la Pi en la PC sin el carro (opción --simulado).
"""
import glob
import json
import os
import threading
import time

import config_carro as C
from comun import ACTIONS

# Colores que manda el ESP (mismo orden que la tabla del sensor de color del proyecto).
# AMARILLO = marca de bifurcación: siempre frena y pregunta qué rama tomar.
COLORES = ["NEGRO", "BLANCO", "ROJO", "VERDE", "AZUL", "AMARILLO"]
AMARILLO = 5


def nombre_color(i):
    return COLORES[i] if 0 <= i < len(COLORES) else "?"


# ======================================================================
#  ESP32 por serial
# ======================================================================
def buscar_puerto():
    if os.environ.get("CARRITO_PUERTO"):          # para probar en otra compu (ej. COM3 en Windows)
        return os.environ["CARRITO_PUERTO"]
    if C.PUERTO_SERIAL:
        return C.PUERTO_SERIAL
    candidatos = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    if not candidatos:
        raise RuntimeError("No encontré el ESP32. ¿Está conectado por USB? "
                           "Revisa con `ls /dev/tty*` y pon PUERTO_SERIAL en config_carro.py")
    return candidatos[0]


class ESP:
    """Recibe 'S,izq,der[,color,rojos,verdes,azules[,amarillos]]' del ESP en un hilo aparte
    y le manda 'M,dir,giro' (también 'V,1|2' para la velocidad y 'R' para los contadores)."""

    def __init__(self, puerto=None, baudios=C.BAUDIOS):
        import serial                                    # pip install pyserial
        self.puerto = puerto or buscar_puerto()
        self.ser = serial.Serial(self.puerto, baudios, timeout=0.1)
        # (01/12/2026) el ESP32 se quedó COLGADO tras una corrida y abrir el puerto ya no lo reiniciaba (no mandaba
        # nada): reiniciarlo siempre a propósito con el pulso en EN (RTS). Arranca y manda lecturas en ~0,2 s.
        self.reiniciar_esp()
        time.sleep(3.0)                                  # el ESP se reinicia al abrir el puerto (en la Pi tarda más)
        self.ser.reset_input_buffer()
        self._cond = threading.Condition()
        self._escribir = threading.Lock()                 # la interfaz también manda órdenes (ajustes)
        self.crudo = None; self.t_lectura = 0.0; self.n = 0; self._leido = 0
        self.color = -1; self.contadores = (0, 0, 0)       # color confirmado y segmentos r/v/a
        self.amarillos = 0                                   # marcas de bifurcación pasadas
        self.mensajes = []
        self._vivo = True
        self._hilo = threading.Thread(target=self._leer, daemon=True)
        self._hilo.start()

    def _leer(self):
        while self._vivo:
            try:
                txt = self.ser.readline().decode("ascii", "ignore").strip()
            except Exception:
                continue
            if not txt:
                continue
            if txt.startswith("#") or txt.startswith("A,") or txt.startswith("K,"):
                self.mensajes.append(txt)                 # avisos y respuestas a ajustes / calibración
                del self.mensajes[:-200]
                continue
            partes = txt.split(",")
            if len(partes) in (3, 7, 8) and partes[0] == "S":
                try:
                    valores = [int(x) for x in partes[1:]]
                except ValueError:
                    continue
                with self._cond:
                    self.crudo = (valores[0], valores[1]); self.t_lectura = time.monotonic(); self.n += 1
                    if len(valores) >= 6:
                        self.color = valores[2]; self.contadores = tuple(valores[3:6])
                    if len(valores) == 7:
                        self.amarillos = valores[6]
                    self._cond.notify_all()

    def reiniciar_esp(self):
        """Reinicia el ESP32 con el pulso de la placa (DTR suelto = GPIO0 alto, RTS = EN abajo 0,1 s).
        Arranca normal (no en modo de carga) y vuelve a mandar lecturas en ~0,2 s, con los motores frenados."""
        try:
            self.ser.dtr = False
            self.ser.rts = True; time.sleep(0.1); self.ser.rts = False
        except Exception:
            pass

    def esperar_lectura(self, timeout=C.SIN_LECTURAS_SEG):
        """Espera la siguiente lectura nueva. Devuelve (izq, der) crudos o None si no llegó."""
        with self._cond:
            if not self._cond.wait_for(lambda: self.n > self._leido, timeout):
                return None
            self._leido = self.n
            return self.crudo

    def enviar_texto(self, texto):
        """Manda una línea al ESP (desde cualquier hilo)."""
        with self._escribir:
            self.ser.write((texto + "\n").encode("ascii"))

    def enviar(self, direccion, giro):
        self.enviar_texto(f"M,{int(direccion)},{int(giro)}")

    def velocidad(self, nivel):
        """1 = normal (con la que se entrenó), 2 = rápida."""
        self.enviar_texto(f"V,{2 if nivel == 2 else 1}")

    def reiniciar_contadores(self):
        self.enviar_texto("R")

    def cerrar(self):
        try:
            self.enviar(0, 0)
        except Exception:
            pass
        self._vivo = False
        self._hilo.join(timeout=0.5)
        self.ser.close()


class ESPSimulado:
    """Finge ser el ESP32 con el simulador. Las lecturas salen 'al revés'
    (blanco alto, negro bajo) a propósito, para probar que la calibración lo corrige.
    Colores: si `colores=True`, antes de cada bifurcación aparece un segmento AMARILLO
    (como una marca de color en la pista); `lado_pedido` guarda la rama que pide el simulador."""
    BLANCO, NEGRO = 3800, 400

    def __init__(self, semilla=1, aleatorio=False, tiempo_real=False, pista=C.TIPO_PISTA, colores=False):
        from simulador import Env
        C.OFF_MAX = max(C.OFF_MAX, 0.25)   # como optimizar_conductor: el carro real puede alejarse más al maniobrar
        self.env = Env(semilla, aleatorio, pista=pista)
        self.env.reset()
        self.tiempo_real = tiempo_real
        self.orden = (0, 0); self.primera = True
        self.terminado = False; self.completo = False
        self.puerto = "simulador"
        self.mensajes = []
        self.colores = colores; self.color = 1; self.contadores = (0, 0, 0); self.amarillos = 0
        self._marca = 0; self.lado_pedido = None
        if colores:      # como la marca amarilla real: se ve con los sensores de la cinta ~3 cm dentro de la V
            self.env.bif_aviso_idx = [i0 + int(0.03 / C.DS) for i0, _, _ in self.env.tr.bifs]

    def _crudo(self, v):
        return int(round(self.BLANCO + v * (self.NEGRO - self.BLANCO)))

    def esperar_lectura(self, timeout=None):
        if self.terminado:
            return None
        if self.primera:
            self.primera = False
        elif self.orden[0] != 0:                     # con el motor parado el carro no se mueve
            if self.tiempo_real:
                time.sleep(C.DT)
            _, _, done, ok = self.env.step(ACTIONS.index(self.orden))
            if done:
                self.terminado = True; self.completo = ok
            if self.colores and self.env.aviso_bif is not None:   # marca amarilla antes de la V
                self._marca = 6; self.lado_pedido = self.env.aviso_bif
                self.amarillos += 1
        if self.colores:
            self.color = AMARILLO if self._marca > 0 else 1
            self._marca = max(0, self._marca - 1)
        l, r = self.env.lecturas()
        return self._crudo(l), self._crudo(r)

    def enviar(self, direccion, giro):
        lenta = int(direccion) == -2                 # reversa lenta (acción retroceder): 70 % de la velocidad
        if lenta != getattr(self, "_lenta", False):
            self.env.v_at = self.env.v_at * 0.7 if lenta else self.env.v_at / 0.7
            self._lenta = lenta
        self.orden = (-1 if lenta else int(direccion), int(giro))
        if self.orden[0] == 0:
            self.env.v_real = 0.0                    # frenado: el carro queda quieto (sin inercia)

    def velocidad(self, nivel):
        pass

    def reiniciar_contadores(self):
        self.contadores = (0, 0, 0); self.amarillos = 0

    def cerrar(self):
        self.enviar(0, 0)

    def calibracion(self):
        return Calibracion({"izq": {"blanco": self.BLANCO, "negro": self.NEGRO},
                            "der": {"blanco": self.BLANCO, "negro": self.NEGRO}})


def abrir_esp(simulado=False, **kw):
    return ESPSimulado(**kw) if simulado else ESP()


# ======================================================================
#  Calibración: crudo -> 0..1 (1 = encima de la línea)
# ======================================================================
class Calibracion:
    def __init__(self, datos):
        self.datos = datos

    @classmethod
    def cargar(cls, ruta=C.ARCHIVO_CALIBRACION):
        try:
            with open(ruta, encoding="utf-8") as f:
                return cls(json.load(f))
        except FileNotFoundError:
            raise RuntimeError(f"No existe {ruta}. Primero corre: python3 pi_calibrar.py")

    def guardar(self, ruta=C.ARCHIVO_CALIBRACION):
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, indent=2, ensure_ascii=False)

    @staticmethod
    def _norm(v, c):
        # funciona aunque el sensor dé el valor al revés (negro < blanco)
        x = (v - c["blanco"]) / (c["negro"] - c["blanco"])
        return min(1.0, max(0.0, x))

    def normalizar(self, crudo):
        izq, der = crudo
        return self._norm(izq, self.datos["izq"]), self._norm(der, self.datos["der"])


# ======================================================================
#  Motores: ejecutar una de las 6 acciones
# ======================================================================
class ActuadorESP:
    """El ESP maneja el puente H y el servo. Hay que mandar la orden en cada ciclo
    (si deja de llegar por 300 ms, el ESP para el motor)."""

    def __init__(self, esp):
        self.esp = esp

    def mover(self, direccion, giro):
        self.esp.enviar(direccion, giro)

    def reversa_lenta(self, giro):
        """La acción 'retroceder' de un color: atrás con el PWM lento del ESP (ajuste rl)."""
        self.esp.enviar(-2, giro)

    def accion(self, a):
        self.mover(*ACTIONS[a])

    def parar(self):
        self.mover(0, 0)

    def cerrar(self):
        self.parar()


class ActuadorGPIO:
    """La Pi maneja el puente H y el servo con gpiozero (en la Pi 5 usa lgpio)."""

    def __init__(self):
        from gpiozero import AngularServo, Motor
        self.motor = Motor(forward=C.GPIO_MOTOR_ADELANTE, backward=C.GPIO_MOTOR_ATRAS,
                           enable=C.GPIO_MOTOR_ENABLE, pwm=True)
        self.servo = AngularServo(C.GPIO_SERVO, min_angle=-90, max_angle=90,
                                  min_pulse_width=0.0005, max_pulse_width=0.0025)
        self.parar()

    def mover(self, direccion, giro):
        if C.SERVO_INVERTIDO:
            giro = -giro
        self.servo.angle = C.SERVO_CENTRO_GRADOS + giro * C.DMAX_GRADOS
        if direccion > 0:
            self.motor.forward(C.VELOCIDAD_PWM)
        elif direccion < 0:
            self.motor.backward(C.VELOCIDAD_PWM)
        else:
            self.motor.stop()

    def accion(self, a):
        self.mover(*ACTIONS[a])

    def parar(self):
        self.motor.stop()
        self.servo.angle = C.SERVO_CENTRO_GRADOS

    def cerrar(self):
        self.parar()
        self.motor.close(); self.servo.close()


def crear_actuador(esp):
    if isinstance(esp, ESPSimulado) or C.ACTUADOR == "esp":
        return ActuadorESP(esp)
    if C.ACTUADOR == "gpio":
        return ActuadorGPIO()
    raise ValueError(f"ACTUADOR debe ser 'esp' o 'gpio', no {C.ACTUADOR!r}")
