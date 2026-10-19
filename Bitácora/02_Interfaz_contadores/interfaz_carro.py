# ===== Raspberry Pi: interfaz Tkinter + lectura I2C =====
# Proyecto carro seguidor de linea - MT7003
# PASO 1: mostrar en una interfaz los datos que ya llegan desde el ESP32.

import time
import threading
import queue
import tkinter as tk
from tkinter import ttk
from smbus2 import SMBus, i2c_msg

# ---------------------------
# Configuracion I2C existente
# ---------------------------
BUS = 1
DIR_ESP = 0x08
CMD_REINICIAR = 1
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

# La hebra I2C manda los datos a la interfaz mediante esta cola.
cola_datos = queue.Queue()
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


def tarea_i2c():
    """Se ejecuta aparte para no congelar la interfaz grafica."""
    try:
        with SMBus(BUS) as bus:
            try:
                # Conserva el comportamiento del programa original:
                # al iniciar, pone los contadores del ESP32 en cero.
                bus.write_byte(DIR_ESP, CMD_REINICIAR)
                cola_datos.put(("estado", "ESP32 conectado"))
                print("ESP32 encontrado, contadores reiniciados")
            except OSError:
                cola_datos.put(("estado", "ESP32 NO responde"))
                print("El ESP32 no responde. Revisar SDA, SCL, GND y alimentacion")
                return

            time.sleep(0.1)
            ultimo = None
            errores = 0

            while not detener_lectura.is_set():
                try:
                    datos = leer_esp(bus)
                except OSError:
                    cola_datos.put(("estado", "Sin respuesta del ESP32"))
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

                        # Seguimos mostrando los datos en terminal para depuracion.
                        print(
                            f"color: {nombre:7s} | "
                            f"rojos={rojos} verdes={verdes} azules={azules}"
                        )

                        # Y al mismo tiempo los enviamos a la interfaz.
                        cola_datos.put(
                            ("datos", color, nombre, rojos, verdes, azules)
                        )
                        cola_datos.put(("estado", "ESP32 conectado"))
                        ultimo = actual

                time.sleep(PERIODO)

    except Exception as e:
        cola_datos.put(("estado", f"Error: {e}"))
        print(f"Error inesperado en I2C: {e}")


# ---------------------------
# Interfaz grafica
# ---------------------------
root = tk.Tk()
root.title("Carro seguidor de pista")
root.geometry("620x430")
root.minsize(560, 390)

# Variables que se muestran en pantalla.
var_estado = tk.StringVar(value="Conectando con ESP32...")
var_color = tk.StringVar(value="-")
var_rojos = tk.StringVar(value="0")
var_verdes = tk.StringVar(value="0")
var_azules = tk.StringVar(value="0")
var_errores = tk.StringVar(value="0")

marco = ttk.Frame(root, padding=24)
marco.pack(fill="both", expand=True)

# Titulo
lbl_titulo = ttk.Label(
    marco,
    text="CARRO SEGUIDOR DE PISTA",
    font=("Arial", 20, "bold"),
)
lbl_titulo.pack(pady=(0, 20))

# Estado de comunicacion
frame_estado = ttk.Frame(marco)
frame_estado.pack(fill="x", pady=(0, 18))

ttk.Label(frame_estado, text="Comunicacion:", font=("Arial", 11, "bold")).pack(
    side="left"
)
ttk.Label(frame_estado, textvariable=var_estado, font=("Arial", 11)).pack(
    side="left", padx=(8, 0)
)

# Ultimo color
frame_color = ttk.LabelFrame(marco, text="Lectura actual", padding=15)
frame_color.pack(fill="x", pady=(0, 18))

ttk.Label(frame_color, text="Color detectado:", font=("Arial", 12)).pack(side="left")
ttk.Label(
    frame_color,
    textvariable=var_color,
    font=("Arial", 16, "bold"),
).pack(side="left", padx=15)

# Contadores
frame_conteo = ttk.LabelFrame(marco, text="Conteo de segmentos", padding=18)
frame_conteo.pack(fill="x")

for columna in range(3):
    frame_conteo.columnconfigure(columna, weight=1)

# Encabezados
ttk.Label(frame_conteo, text="ROJO", font=("Arial", 12, "bold")).grid(
    row=0, column=0, padx=20, pady=(0, 8)
)
ttk.Label(frame_conteo, text="VERDE", font=("Arial", 12, "bold")).grid(
    row=0, column=1, padx=20, pady=(0, 8)
)
ttk.Label(frame_conteo, text="AZUL", font=("Arial", 12, "bold")).grid(
    row=0, column=2, padx=20, pady=(0, 8)
)

# Valores
ttk.Label(frame_conteo, textvariable=var_rojos, font=("Arial", 28, "bold")).grid(
    row=1, column=0, padx=20, pady=5
)
ttk.Label(frame_conteo, textvariable=var_verdes, font=("Arial", 28, "bold")).grid(
    row=1, column=1, padx=20, pady=5
)
ttk.Label(frame_conteo, textvariable=var_azules, font=("Arial", 28, "bold")).grid(
    row=1, column=2, padx=20, pady=5
)

# Diagnostico
frame_diag = ttk.Frame(marco)
frame_diag.pack(fill="x", pady=(16, 0))
ttk.Label(frame_diag, text="Paquetes con checksum incorrecto:").pack(side="left")
ttk.Label(frame_diag, textvariable=var_errores).pack(side="left", padx=(6, 0))


def actualizar_interfaz():
    """Procesa los datos recibidos sin bloquear el hilo principal de Tkinter."""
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

            elif tipo == "estado":
                var_estado.set(mensaje[1])

            elif tipo == "errores":
                var_errores.set(str(mensaje[1]))

    except queue.Empty:
        pass

    root.after(50, actualizar_interfaz)


def cerrar_programa():
    detener_lectura.set()
    root.destroy()


root.protocol("WM_DELETE_WINDOW", cerrar_programa)

# Arranca el lector I2C en segundo plano.
hilo_i2c = threading.Thread(target=tarea_i2c, daemon=True)
hilo_i2c.start()

# Empieza a revisar la cola de datos.
root.after(50, actualizar_interfaz)
root.mainloop()
