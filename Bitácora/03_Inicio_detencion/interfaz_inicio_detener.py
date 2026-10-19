# ===== Raspberry Pi: interfaz Tkinter + lectura I2C =====
# Proyecto carro seguidor de linea - MT7003
# PASO 2: datos reales + botones START / STOP por I2C.

import time
import threading
import queue
import tkinter as tk
from tkinter import ttk
from smbus2 import SMBus, i2c_msg

# ---------------------------
# Configuracion I2C
# ---------------------------
BUS = 1
DIR_ESP = 0x08

CMD_REINICIAR = 0x01
CMD_START = 0x10
CMD_STOP = 0x11

N_BYTES = 5
PERIODO = 0.05

NOMBRES = {
    0: "NEGRO",
    1: "BLANCO",
    2: "ROJO",
    3: "VERDE",
    4: "AZUL",
    255: "?",
}

# La hebra I2C envia datos a la interfaz por esta cola.
cola_datos = queue.Queue()

# La interfaz envia ordenes a la hebra I2C por esta otra cola.
# Esto evita que Tkinter y el lector I2C intenten usar SMBus al mismo tiempo.
cola_comandos = queue.Queue()

detener_lectura = threading.Event()


def leer_esp(bus):
    """Lee 5 bytes: color, rojos, verdes, azules, checksum."""
    msg = i2c_msg.read(DIR_ESP, N_BYTES)
    bus.i2c_rdwr(msg)
    datos = list(msg)

    xor = 0
    for b in datos[:4]:
        xor ^= b

    if xor != datos[4]:
        return None

    return datos


def enviar_pendientes(bus):
    """Envia los comandos que haya puesto la interfaz en la cola."""
    while True:
        try:
            cmd, nombre = cola_comandos.get_nowait()
        except queue.Empty:
            break

        try:
            bus.write_byte(DIR_ESP, cmd)
            cola_datos.put(("comando_ok", cmd, nombre))
            print(f">> enviado al ESP32: {nombre} (0x{cmd:02X})")
        except OSError as e:
            cola_datos.put(("comando_error", nombre, str(e)))
            print(f">> ERROR enviando {nombre}: {e}")


def tarea_i2c():
    """Se ejecuta aparte para no congelar la interfaz grafica."""
    try:
        with SMBus(BUS) as bus:
            try:
                bus.write_byte(DIR_ESP, CMD_REINICIAR)
                cola_datos.put(("estado_com", "ESP32 conectado"))
                print("ESP32 encontrado, contadores reiniciados")
            except OSError:
                cola_datos.put(("estado_com", "ESP32 NO responde"))
                print("El ESP32 no responde. Revisar SDA, SCL, GND y alimentacion")
                return

            time.sleep(0.1)

            ultimo = None
            errores = 0

            while not detener_lectura.is_set():
                # Primero atendemos botones START/STOP.
                enviar_pendientes(bus)

                try:
                    datos = leer_esp(bus)
                except OSError:
                    cola_datos.put(("estado_com", "Sin respuesta del ESP32"))
                    print("sin respuesta del ESP32, reintentando...")
                    time.sleep(0.5)
                    continue

                if datos is None:
                    errores += 1
                    cola_datos.put(("errores", errores))
                    print(f"dato corrupto (checksum malo). total errores: {errores}")
                else:
                    color, rojos, verdes, azules, _ = datos
                    actual = (color, rojos, verdes, azules)

                    if actual != ultimo:
                        nombre = NOMBRES.get(color, f"DESCONOCIDO({color})")

                        print(
                            f"color: {nombre:7s} | "
                            f"rojos={rojos} verdes={verdes} azules={azules}"
                        )

                        cola_datos.put(
                            ("datos", color, nombre, rojos, verdes, azules)
                        )
                        cola_datos.put(("estado_com", "ESP32 conectado"))
                        ultimo = actual

                time.sleep(PERIODO)

    except Exception as e:
        cola_datos.put(("estado_com", f"Error: {e}"))
        print(f"Error inesperado en I2C: {e}")


# ---------------------------
# Interfaz grafica
# ---------------------------
root = tk.Tk()
root.title("Carro seguidor de pista")
root.geometry("680x560")
root.minsize(620, 520)

var_estado_com = tk.StringVar(value="Conectando con ESP32...")
var_estado_carro = tk.StringVar(value="DETENIDO")
var_color = tk.StringVar(value="-")
var_rojos = tk.StringVar(value="0")
var_verdes = tk.StringVar(value="0")
var_azules = tk.StringVar(value="0")
var_errores = tk.StringVar(value="0")
var_ultimo_comando = tk.StringVar(value="Ninguno")

marco = ttk.Frame(root, padding=24)
marco.pack(fill="both", expand=True)

lbl_titulo = ttk.Label(
    marco,
    text="CARRO SEGUIDOR DE PISTA",
    font=("Arial", 20, "bold"),
)
lbl_titulo.pack(pady=(0, 18))

# Estado de comunicacion
frame_estado = ttk.Frame(marco)
frame_estado.pack(fill="x", pady=(0, 12))

ttk.Label(
    frame_estado,
    text="Comunicacion:",
    font=("Arial", 11, "bold")
).pack(side="left")

ttk.Label(
    frame_estado,
    textvariable=var_estado_com,
    font=("Arial", 11)
).pack(side="left", padx=(8, 0))

# START / STOP
frame_control = ttk.LabelFrame(marco, text="Control del carro", padding=15)
frame_control.pack(fill="x", pady=(0, 16))

frame_botones = ttk.Frame(frame_control)
frame_botones.pack()

btn_start = ttk.Button(frame_botones, text="INICIAR", width=18)
btn_start.grid(row=0, column=0, padx=10, pady=5)

btn_stop = ttk.Button(frame_botones, text="DETENER", width=18)
btn_stop.grid(row=0, column=1, padx=10, pady=5)

frame_estado_carro = ttk.Frame(frame_control)
frame_estado_carro.pack(pady=(10, 0))

ttk.Label(
    frame_estado_carro,
    text="Estado:",
    font=("Arial", 12, "bold")
).pack(side="left")

ttk.Label(
    frame_estado_carro,
    textvariable=var_estado_carro,
    font=("Arial", 14, "bold")
).pack(side="left", padx=(10, 0))

# Lectura actual
frame_color = ttk.LabelFrame(marco, text="Lectura actual", padding=15)
frame_color.pack(fill="x", pady=(0, 16))

ttk.Label(
    frame_color,
    text="Color detectado:",
    font=("Arial", 12)
).pack(side="left")

ttk.Label(
    frame_color,
    textvariable=var_color,
    font=("Arial", 16, "bold")
).pack(side="left", padx=15)

# Conteos
frame_conteo = ttk.LabelFrame(marco, text="Conteo de segmentos", padding=18)
frame_conteo.pack(fill="x")

for columna in range(3):
    frame_conteo.columnconfigure(columna, weight=1)

for col, titulo in enumerate(("ROJO", "VERDE", "AZUL")):
    ttk.Label(
        frame_conteo,
        text=titulo,
        font=("Arial", 12, "bold")
    ).grid(row=0, column=col, padx=20, pady=(0, 8))

for col, variable in enumerate((var_rojos, var_verdes, var_azules)):
    ttk.Label(
        frame_conteo,
        textvariable=variable,
        font=("Arial", 28, "bold")
    ).grid(row=1, column=col, padx=20, pady=5)

# Diagnostico
frame_diag = ttk.Frame(marco)
frame_diag.pack(fill="x", pady=(14, 0))

ttk.Label(frame_diag, text="Ultimo comando:").grid(row=0, column=0, sticky="w")
ttk.Label(
    frame_diag,
    textvariable=var_ultimo_comando,
    font=("Arial", 10, "bold")
).grid(row=0, column=1, sticky="w", padx=(6, 0))

ttk.Label(
    frame_diag,
    text="Paquetes con checksum incorrecto:"
).grid(row=1, column=0, sticky="w", pady=(6, 0))

ttk.Label(
    frame_diag,
    textvariable=var_errores
).grid(row=1, column=1, sticky="w", padx=(6, 0), pady=(6, 0))


def pedir_start():
    """No toca SMBus directamente: pone la orden en la cola."""
    cola_comandos.put((CMD_START, "START"))


def pedir_stop():
    """No toca SMBus directamente: pone la orden en la cola."""
    cola_comandos.put((CMD_STOP, "STOP"))


btn_start.config(command=pedir_start)
btn_stop.config(command=pedir_stop)


def actualizar_botones():
    """Evita mandar START/STOP repetidamente por accidente."""
    if var_estado_carro.get() == "EN MOVIMIENTO":
        btn_start.state(["disabled"])
        btn_stop.state(["!disabled"])
    else:
        btn_start.state(["!disabled"])
        btn_stop.state(["disabled"])


def actualizar_interfaz():
    """Procesa datos recibidos sin bloquear Tkinter."""
    try:
        while True:
            mensaje = cola_datos.get_nowait()
            tipo = mensaje[0]

            if tipo == "datos":
                _, color, nombre, rojos, verdes, azules = mensaje
                var_color.set(nombre)
                var_rojos.set(str(rojos))
                var_verdes.set(str(verdes))
                var_azules.set(str(azules))

            elif tipo == "estado_com":
                var_estado_com.set(mensaje[1])

            elif tipo == "errores":
                var_errores.set(str(mensaje[1]))

            elif tipo == "comando_ok":
                _, cmd, nombre = mensaje
                var_ultimo_comando.set(f"{nombre} enviado")

                if cmd == CMD_START:
                    var_estado_carro.set("EN MOVIMIENTO")
                elif cmd == CMD_STOP:
                    var_estado_carro.set("DETENIDO")

                actualizar_botones()

            elif tipo == "comando_error":
                _, nombre, detalle = mensaje
                var_ultimo_comando.set(f"ERROR enviando {nombre}")
                var_estado_com.set("Error al enviar comando")

    except queue.Empty:
        pass

    root.after(50, actualizar_interfaz)


def cerrar_programa():
    # Antes de cerrar intentamos dejar el carro detenido.
    cola_comandos.put((CMD_STOP, "STOP"))
    time.sleep(0.08)
    detener_lectura.set()
    root.destroy()


# Estado inicial
actualizar_botones()

root.protocol("WM_DELETE_WINDOW", cerrar_programa)

hilo_i2c = threading.Thread(target=tarea_i2c, daemon=True)
hilo_i2c.start()

root.after(50, actualizar_interfaz)
root.mainloop()
