# ===== Raspberry Pi: interfaz Tkinter + I2C =====
# Proyecto carro seguidor de linea - MT7003
# PASO 3D:
# - START / STOP reales por I2C
# - Conteos reales desde ESP32
# - Asociacion color -> accion con BOTONES (sin menus desplegables)
# - Si se elige una accion ya usada, se intercambian automaticamente las acciones
# - Seleccion de ruta de bifurcacion
# - Envio automatico de accion cuando aparece un nuevo segmento de color

import time
import threading
import queue
import tkinter as tk
from tkinter import ttk, messagebox
from smbus2 import SMBus, i2c_msg

# ------------------------------------------------------------
# I2C
# ------------------------------------------------------------
BUS = 1
DIR_ESP = 0x08

CMD_REINICIAR = 0x01
CMD_START = 0x10
CMD_STOP = 0x11

CMD_FRENAR = 0x20
CMD_RETROCEDER = 0x21
CMD_CAMBIAR_VELOCIDAD = 0x22

N_BYTES = 5
PERIODO = 0.05

NOMBRES = {
    0: "NEGRO",
    1: "BLANCO",
    2: "ROJO",
    3: "VERDE",
    4: "AZUL",
    255: "-",
}

COMANDOS_ACCION = {
    "Frenar": CMD_FRENAR,
    "Retroceder": CMD_RETROCEDER,
    "Cambiar velocidad": CMD_CAMBIAR_VELOCIDAD,
}

ACCIONES = ["Frenar", "Retroceder", "Cambiar velocidad"]

config_acciones = {
    "ROJO": "Frenar",
    "VERDE": "Retroceder",
    "AZUL": "Cambiar velocidad",
}

cola_datos = queue.Queue()
cola_comandos = queue.Queue()
detener_lectura = threading.Event()


def leer_esp(bus):
    """Lee [color, rojos, verdes, azules, checksum]."""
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


# ------------------------------------------------------------
# INTERFAZ
# ------------------------------------------------------------
root = tk.Tk()
root.title("Carro seguidor de pista")
root.geometry("1050x570")
root.minsize(950, 530)

# Mejora la respuesta visual en escritorio remoto
root.option_add("*Font", ("Arial", 10))

var_estado_com = tk.StringVar(value="Conectando con ESP32...")
var_estado_carro = tk.StringVar(value="DETENIDO")
var_color = tk.StringVar(value="-")

var_rojos = tk.StringVar(value="0")
var_verdes = tk.StringVar(value="0")
var_azules = tk.StringVar(value="0")

var_errores = tk.StringVar(value="0")
var_ultimo_comando = tk.StringVar(value="Ninguno")
var_ultimo_evento = tk.StringVar(value="Esperando...")

var_accion_rojo = tk.StringVar(value=config_acciones["ROJO"])
var_accion_verde = tk.StringVar(value=config_acciones["VERDE"])
var_accion_azul = tk.StringVar(value=config_acciones["AZUL"])

vars_accion = {
    "ROJO": var_accion_rojo,
    "VERDE": var_accion_verde,
    "AZUL": var_accion_azul,
}

var_bifurcacion = tk.StringVar(value="IZQUIERDA")

principal = ttk.Frame(root, padding=10)
principal.pack(fill="both", expand=True)

ttk.Label(
    principal,
    text="CARRO SEGUIDOR DE PISTA",
    font=("Arial", 18, "bold")
).pack(pady=(0, 6))

barra_superior = ttk.Frame(principal)
barra_superior.pack(fill="x", pady=(0, 6))

ttk.Label(
    barra_superior,
    text="Comunicacion:",
    font=("Arial", 10, "bold")
).pack(side="left")

ttk.Label(
    barra_superior,
    textvariable=var_estado_com
).pack(side="left", padx=(6, 0))

contenido = ttk.Frame(principal)
contenido.pack(fill="both", expand=True)
contenido.columnconfigure(0, weight=3)
contenido.columnconfigure(1, weight=2)
contenido.rowconfigure(0, weight=1)

izquierda = ttk.Frame(contenido)
izquierda.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

derecha = ttk.Frame(contenido)
derecha.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

# ------------------------------------------------------------
# COLUMNA IZQUIERDA
# ------------------------------------------------------------
frame_control = ttk.LabelFrame(izquierda, text="Control del carro", padding=8)
frame_control.pack(fill="x", pady=(0, 6))

fila_botones = ttk.Frame(frame_control)
fila_botones.pack()

btn_start = ttk.Button(fila_botones, text="INICIAR", width=16)
btn_start.grid(row=0, column=0, padx=6)

btn_stop = ttk.Button(fila_botones, text="DETENER", width=16)
btn_stop.grid(row=0, column=1, padx=6)

fila_estado = ttk.Frame(frame_control)
fila_estado.pack(pady=(5, 0))

ttk.Label(
    fila_estado,
    text="Estado:",
    font=("Arial", 11, "bold")
).pack(side="left")

ttk.Label(
    fila_estado,
    textvariable=var_estado_carro,
    font=("Arial", 12, "bold")
).pack(side="left", padx=(8, 0))


# ------------------------------------------------------------
# ASOCIACION COLOR - ACCION SIN COMBOBOX
# ------------------------------------------------------------
frame_config = ttk.LabelFrame(
    izquierda,
    text="Asociacion color - accion",
    padding=8
)
frame_config.pack(fill="x", pady=(0, 6))

ttk.Label(frame_config, text="Color", font=("Arial", 10, "bold")).grid(
    row=0, column=0, padx=5, pady=(0, 4)
)
ttk.Label(frame_config, text="Frenar", font=("Arial", 10, "bold")).grid(
    row=0, column=1, padx=3, pady=(0, 4)
)
ttk.Label(frame_config, text="Retroceder", font=("Arial", 10, "bold")).grid(
    row=0, column=2, padx=3, pady=(0, 4)
)
ttk.Label(frame_config, text="Cambiar velocidad", font=("Arial", 10, "bold")).grid(
    row=0, column=3, padx=3, pady=(0, 4)
)


def elegir_accion(color, nueva_accion):
    """
    Cambia la accion de un color.
    Si esa accion ya pertenece a otro color, intercambia ambas automaticamente.
    """
    if var_estado_carro.get() == "EN MOVIMIENTO":
        # Restaurar el valor anterior porque el Radiobutton cambia la variable antes del command.
        vars_accion[color].set(config_acciones[color])
        messagebox.showerror(
            "Configuracion bloqueada",
            "La relacion color-accion solo puede modificarse cuando el carro esta detenido."
        )
        return

    accion_anterior = config_acciones[color]

    if nueva_accion == accion_anterior:
        return

    # Buscar quien tiene actualmente la accion elegida.
    otro_color = None
    for c, accion in config_acciones.items():
        if c != color and accion == nueva_accion:
            otro_color = c
            break

    # El color seleccionado recibe la nueva accion.
    config_acciones[color] = nueva_accion
    vars_accion[color].set(nueva_accion)

    # Si estaba ocupada, el otro color recibe la accion anterior.
    if otro_color is not None:
        config_acciones[otro_color] = accion_anterior
        vars_accion[otro_color].set(accion_anterior)

        texto = (
            f"Intercambio: {color} -> {nueva_accion} | "
            f"{otro_color} -> {accion_anterior}"
        )
    else:
        texto = f"Configuracion: {color} -> {nueva_accion}"

    var_ultimo_evento.set(texto)
    print(f">> {texto}")


for fila, color in enumerate(("ROJO", "VERDE", "AZUL"), start=1):
    ttk.Label(
        frame_config,
        text=color,
        font=("Arial", 10, "bold")
    ).grid(row=fila, column=0, sticky="w", padx=5, pady=3)

    for col, accion in enumerate(ACCIONES, start=1):
        rb = ttk.Radiobutton(
            frame_config,
            variable=vars_accion[color],
            value=accion,
            command=lambda c=color, a=accion: elegir_accion(c, a)
        )
        rb.grid(row=fila, column=col, padx=8, pady=3)

ttk.Label(
    frame_config,
    text="Al elegir una accion ya asignada, las acciones se intercambian automaticamente.",
    font=("Arial", 9)
).grid(row=4, column=0, columnspan=4, sticky="w", padx=5, pady=(5, 0))

# Bifurcacion
frame_bif = ttk.LabelFrame(izquierda, text="Ruta en bifurcacion", padding=8)
frame_bif.pack(fill="x", pady=(0, 6))

ttk.Radiobutton(
    frame_bif,
    text="Izquierda",
    value="IZQUIERDA",
    variable=var_bifurcacion
).pack(side="left", padx=18)

ttk.Radiobutton(
    frame_bif,
    text="Derecha",
    value="DERECHA",
    variable=var_bifurcacion
).pack(side="left", padx=18)

# Lectura actual
frame_color = ttk.LabelFrame(izquierda, text="Lectura actual", padding=8)
frame_color.pack(fill="x")

ttk.Label(
    frame_color,
    text="Color detectado:",
    font=("Arial", 11)
).pack(side="left")

ttk.Label(
    frame_color,
    textvariable=var_color,
    font=("Arial", 14, "bold")
).pack(side="left", padx=10)


# ------------------------------------------------------------
# COLUMNA DERECHA
# ------------------------------------------------------------
frame_conteo = ttk.LabelFrame(derecha, text="Conteo de segmentos", padding=10)
frame_conteo.pack(fill="x", pady=(0, 6))

for col in range(3):
    frame_conteo.columnconfigure(col, weight=1)

for col, titulo in enumerate(("ROJO", "VERDE", "AZUL")):
    ttk.Label(
        frame_conteo,
        text=titulo,
        font=("Arial", 11, "bold")
    ).grid(row=0, column=col, padx=8, pady=(0, 4))

for col, variable in enumerate((var_rojos, var_verdes, var_azules)):
    ttk.Label(
        frame_conteo,
        textvariable=variable,
        font=("Arial", 24, "bold")
    ).grid(row=1, column=col, padx=8, pady=2)

frame_diag = ttk.LabelFrame(derecha, text="Estado del sistema", padding=10)
frame_diag.pack(fill="x")

ttk.Label(frame_diag, text="Ultimo evento:").grid(
    row=0, column=0, sticky="nw", pady=3
)
ttk.Label(
    frame_diag,
    textvariable=var_ultimo_evento,
    font=("Arial", 10, "bold"),
    wraplength=320
).grid(row=0, column=1, sticky="w", padx=(8, 0), pady=3)

ttk.Label(frame_diag, text="Ultimo comando:").grid(
    row=1, column=0, sticky="w", pady=3
)
ttk.Label(
    frame_diag,
    textvariable=var_ultimo_comando,
    font=("Arial", 10, "bold")
).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=3)

ttk.Label(frame_diag, text="Errores checksum:").grid(
    row=2, column=0, sticky="w", pady=3
)
ttk.Label(
    frame_diag,
    textvariable=var_errores
).grid(row=2, column=1, sticky="w", padx=(8, 0), pady=3)

ttk.Separator(frame_diag, orient="horizontal").grid(
    row=3, column=0, columnspan=2, sticky="ew", pady=8
)

ttk.Label(
    frame_diag,
    text="Ruta seleccionada:",
    font=("Arial", 10, "bold")
).grid(row=4, column=0, sticky="w", pady=3)

ttk.Label(
    frame_diag,
    textvariable=var_bifurcacion,
    font=("Arial", 10, "bold")
).grid(row=4, column=1, sticky="w", padx=(8, 0), pady=3)

ttk.Label(
    frame_diag,
    text="La webcam usara esta ruta cuando detecte la señal de bifurcacion.",
    wraplength=350
).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))


# ------------------------------------------------------------
# LOGICA
# ------------------------------------------------------------
def pedir_start():
    cola_comandos.put((CMD_START, "START"))


def pedir_stop():
    cola_comandos.put((CMD_STOP, "STOP"))


btn_start.config(command=pedir_start)
btn_stop.config(command=pedir_stop)


def actualizar_botones():
    if var_estado_carro.get() == "EN MOVIMIENTO":
        btn_start.state(["disabled"])
        btn_stop.state(["!disabled"])
    else:
        btn_start.state(["!disabled"])
        btn_stop.state(["disabled"])


def enviar_accion_por_color(color):
    if var_estado_carro.get() != "EN MOVIMIENTO":
        return

    accion = config_acciones[color]
    cmd = COMANDOS_ACCION[accion]

    var_ultimo_evento.set(f"Nuevo segmento {color} -> {accion}")
    cola_comandos.put((cmd, accion.upper()))
    print(f">> NUEVO {color}: accion seleccionada = {accion}")


conteos_previos = None


def procesar_nuevos_segmentos(rojos, verdes, azules):
    global conteos_previos

    actuales = {
        "ROJO": rojos,
        "VERDE": verdes,
        "AZUL": azules,
    }

    if conteos_previos is None:
        conteos_previos = actuales.copy()
        return

    for color in ("ROJO", "VERDE", "AZUL"):
        if actuales[color] > conteos_previos[color]:
            enviar_accion_por_color(color)

    conteos_previos = actuales.copy()


def actualizar_interfaz():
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

                procesar_nuevos_segmentos(rojos, verdes, azules)

            elif tipo == "estado_com":
                var_estado_com.set(mensaje[1])

            elif tipo == "errores":
                var_errores.set(str(mensaje[1]))

            elif tipo == "comando_ok":
                _, cmd, nombre = mensaje
                var_ultimo_comando.set(f"{nombre} enviado")

                if cmd == CMD_START:
                    var_estado_carro.set("EN MOVIMIENTO")
                    var_ultimo_evento.set("Recorrido iniciado")

                elif cmd == CMD_STOP:
                    var_estado_carro.set("DETENIDO")
                    var_color.set("-")
                    var_ultimo_evento.set("Recorrido pausado")

                actualizar_botones()

            elif tipo == "comando_error":
                _, nombre, detalle = mensaje
                var_ultimo_comando.set(f"ERROR enviando {nombre}")
                var_estado_com.set("Error al enviar comando")

    except queue.Empty:
        pass

    # 100 ms es suficiente para la interfaz y reduce trabajo grafico en Pi Connect.
    root.after(100, actualizar_interfaz)


def cerrar_programa():
    cola_comandos.put((CMD_STOP, "STOP"))
    time.sleep(0.08)
    detener_lectura.set()
    root.destroy()


actualizar_botones()
root.protocol("WM_DELETE_WINDOW", cerrar_programa)

hilo_i2c = threading.Thread(target=tarea_i2c, daemon=True)
hilo_i2c.start()

root.after(100, actualizar_interfaz)
root.mainloop()
