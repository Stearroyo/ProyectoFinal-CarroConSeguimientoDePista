# ===== Raspberry Pi: interfaz Tkinter del carro seguidor de pista =====
# Proyecto carro seguidor de linea - MT7003
#
# Es la interfaz del proyecto (Bitacora/04_Acciones_colores_bifurcacion), con el mismo
# diseno y las mismas funciones, pero conectada al programa nuevo:
#   - el ESP32 va conectado a la Pi por USB (no por I2C) con esp32/carrito_esp32/carrito_esp32.ino
#   - la Pi maneja el carro (pi_conducir.py): conductor predictivo, regla o tabla Q
#   - INICIAR / DETENER, asociacion color -> accion (con intercambio automatico),
#     ruta en la bifurcacion, color actual y conteo de segmentos, como antes
#   - nuevo: accion "Preguntar" (el carro frena y aparece una ventana para decidir: seguir,
#     parar, ruta izquierda/derecha...), accion "Tomar ruta" (toma la ruta seleccionada),
#     botones para tomar una ruta en el momento, y los sensores de linea en vivo
#   - AMARILLO = marca de bifurcacion: SIEMPRE frena y pregunta que rama tomar (izquierda / derecha);
#     al responder empieza la maniobra de la bifurcacion
#   - boton "Calibrar colores": calibra el SENSOR DE COLOR (TCS3200) con el carro detenido
#   - boton "Calibrar sensores de cinta": los dos TCRT5000 (blanco y barrido de lado a lado)
#   - boton "Ajustes del carro": velocidad, direccion e impulso con + / - (quedan guardados en el ESP32;
#     tambien se pueden cambiar con el carro andando)
#
# Uso en la Raspberry Pi:   python3 interfaz_carro.py
# Para probar en la PC sin carro: marcar "Simulador" antes de INICIAR.

import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import config_carro as C
import config_colores as CC
import pi_conducir as PC
from pi_hardware import COLORES as TODOS_LOS_COLORES

# ------------------------------------------------------------
# Acciones (nombre en la interfaz -> nombre en config_colores.py)
# ------------------------------------------------------------
ACCIONES = ["Frenar 10 s", "Retroceder 3 s", "Cambiar velocidad", "Tomar ruta", "Preguntar"]
CODIGO = {
    "Frenar 10 s": "frenar",
    "Retroceder 3 s": "retroceder",
    "Cambiar velocidad": "cambiar_velocidad",
    "Tomar ruta": "rama_elegida",
    "Preguntar": "preguntar",
}
NOMBRE = {v: k for k, v in CODIGO.items()}
# Estas tres son las del proyecto: cada una la tiene un solo color (si se elige una ya usada,
# se intercambian). "Tomar ruta" y "Preguntar" las pueden tener varios colores a la vez.
UNICAS = ("Frenar 10 s", "Retroceder 3 s", "Cambiar velocidad")
# El sensor de color solo reconoce ROJO, VERDE, AZUL y AMARILLO; el piso blanco y el negro son "nada"
NADA = ("BLANCO", "NEGRO", "?")

COLORES = ("ROJO", "VERDE", "AZUL")
COLOR_TK = {"ROJO": "#d33", "VERDE": "#2a2", "AZUL": "#36c", "AMARILLO": "#e0b000", "NEGRO": "#222",
            "BLANCO": "#888", "?": "#888"}
TEXTO_TK = {"AMARILLO": "black"}     # color de la letra sobre cada color (blanco si no está)

config_acciones = {c: NOMBRE.get(CC.ACCION_COLOR.get(c), "Preguntar") for c in COLORES}

estado = {"corriendo": False, "pregunta": None, "fin": None, "falla": None}
respuestas = queue.Queue()


class Preguntador:
    """Lo usa pi_conducir: deja la pregunta en `estado` y espera el clic (el carro queda frenado)."""

    def preguntar(self, color, contadores):
        while not respuestas.empty():
            respuestas.get()
        estado["pregunta"] = (color, contadores)
        r = respuestas.get()
        estado["pregunta"] = None
        return r

    def preguntar_rama(self, contadores, sugerida):
        """Marca AMARILLA (bifurcacion): 'izq', 'der' o 'parar'."""
        return self.preguntar("AMARILLO", contadores)


# ------------------------------------------------------------
# INTERFAZ
# ------------------------------------------------------------
root = tk.Tk()
root.title("Carro seguidor de pista")
root.geometry("1100x690")
root.minsize(980, 650)
root.option_add("*Font", ("Arial", 10))

var_estado_com = tk.StringVar(value="ESP32 por USB: sin conectar (se conecta al INICIAR)")
var_estado_carro = tk.StringVar(value="DETENIDO")
var_color = tk.StringVar(value="-")
var_rojos = tk.StringVar(value="0")
var_verdes = tk.StringVar(value="0")
var_azules = tk.StringVar(value="0")
var_amarillos = tk.StringVar(value="0")
var_ultimo_comando = tk.StringVar(value="Ninguno")
var_ultimo_evento = tk.StringVar(value="Esperando...")
var_bifurcacion = tk.StringVar(value="IZQUIERDA")
vars_accion = {c: tk.StringVar(value=config_acciones[c]) for c in COLORES}

var_conductor = tk.StringVar(value="predictivo")
var_velocidad = tk.IntVar(value=1)
var_simulador = tk.BooleanVar(value=False)
var_linea = tk.StringVar(value="")
var_corrida = tk.StringVar(value="")
var_vel_aviso = tk.StringVar(value="")

principal = ttk.Frame(root, padding=10)
principal.pack(fill="both", expand=True)
ttk.Label(principal, text="CARRO SEGUIDOR DE PISTA", font=("Arial", 18, "bold")).pack(pady=(0, 6))

barra_superior = ttk.Frame(principal)
barra_superior.pack(fill="x", pady=(0, 6))
ttk.Label(barra_superior, text="Comunicacion:", font=("Arial", 10, "bold")).pack(side="left")
ttk.Label(barra_superior, textvariable=var_estado_com).pack(side="left", padx=(6, 0))
# (02/12/2026) número de corrida grande y siempre visible, para las pruebas (pedido de la usuaria)
ttk.Label(barra_superior, textvariable=var_corrida, font=("Arial", 16, "bold"),
          foreground="#1f4e9c").pack(side="right")
# (02/12/2026) aviso grande mientras dura la velocidad 2 (para que se note en la presentación)
ttk.Label(barra_superior, textvariable=var_vel_aviso, font=("Arial", 16, "bold"),
          foreground="#d35400").pack(side="right", padx=(0, 20))

contenido = ttk.Frame(principal)
contenido.pack(fill="both", expand=True)
contenido.columnconfigure(0, weight=3)
contenido.columnconfigure(1, weight=2)
contenido.rowconfigure(0, weight=1)
izquierda = ttk.Frame(contenido)
izquierda.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
derecha = ttk.Frame(contenido)
derecha.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

# ---------------- Control del carro ----------------
frame_control = ttk.LabelFrame(izquierda, text="Control del carro", padding=8)
frame_control.pack(fill="x", pady=(0, 6))
fila_botones = ttk.Frame(frame_control)
fila_botones.pack()
btn_start = ttk.Button(fila_botones, text="INICIAR", width=16)
btn_start.grid(row=0, column=0, padx=6)
btn_stop = ttk.Button(fila_botones, text="DETENER", width=16)
btn_stop.grid(row=0, column=1, padx=6)
fila_herramientas = ttk.Frame(frame_control)
fila_herramientas.pack(pady=(6, 0))
btn_cal_cinta = ttk.Button(fila_herramientas, text="Calibrar sensores de cinta", width=24)
btn_cal_cinta.grid(row=0, column=0, padx=4)
btn_calibrar = ttk.Button(fila_herramientas, text="Calibrar colores", width=18)
btn_calibrar.grid(row=0, column=1, padx=4)
btn_ajustes = ttk.Button(fila_herramientas, text="Ajustes del carro", width=18)
btn_ajustes.grid(row=0, column=2, padx=4)

fila_estado = ttk.Frame(frame_control)
fila_estado.pack(pady=(5, 0))
ttk.Label(fila_estado, text="Estado:", font=("Arial", 11, "bold")).pack(side="left")
ttk.Label(fila_estado, textvariable=var_estado_carro, font=("Arial", 12, "bold")).pack(side="left", padx=(8, 0))

fila_opciones = ttk.Frame(frame_control)
fila_opciones.pack(pady=(6, 0))
ttk.Label(fila_opciones, text="Conductor:").pack(side="left")
combo_conductor = ttk.Combobox(fila_opciones, textvariable=var_conductor, width=11, state="readonly",
                               values=["predictivo", "regla", "tabla"])
combo_conductor.pack(side="left", padx=(4, 14))
ttk.Label(fila_opciones, text="Velocidad:").pack(side="left")
for n in (1, 2):
    ttk.Radiobutton(fila_opciones, text=str(n), value=n, variable=var_velocidad,
                    command=lambda: cambiar_velocidad()).pack(side="left")
ttk.Checkbutton(fila_opciones, text="Simulador (sin carro)", variable=var_simulador).pack(side="left", padx=(14, 0))

# ---------------- Asociacion color - accion ----------------
frame_config = ttk.LabelFrame(izquierda, text="Asociacion color - accion", padding=8)
frame_config.pack(fill="x", pady=(0, 6))
ttk.Label(frame_config, text="Color", font=("Arial", 10, "bold")).grid(row=0, column=0, padx=5, pady=(0, 4))
for col, accion in enumerate(ACCIONES, start=1):
    ttk.Label(frame_config, text=accion, font=("Arial", 10, "bold")).grid(row=0, column=col, padx=3, pady=(0, 4))


def elegir_accion(color, nueva_accion):
    """Cambia la accion de un color. Si es una de las tres del proyecto y ya la tiene otro color,
    se intercambian automaticamente."""
    if estado.get("corriendo"):
        vars_accion[color].set(config_acciones[color])
        messagebox.showerror("Configuracion bloqueada",
                             "La relacion color-accion solo puede modificarse cuando el carro esta detenido.")
        return
    accion_anterior = config_acciones[color]
    if nueva_accion == accion_anterior:
        return
    otro_color = None
    if nueva_accion in UNICAS:
        for c, accion in config_acciones.items():
            if c != color and accion == nueva_accion:
                otro_color = c
                break
    config_acciones[color] = nueva_accion
    vars_accion[color].set(nueva_accion)
    if otro_color is not None:
        config_acciones[otro_color] = accion_anterior
        vars_accion[otro_color].set(accion_anterior)
        texto = f"Intercambio: {color} -> {nueva_accion} | {otro_color} -> {accion_anterior}"
    else:
        texto = f"Configuracion: {color} -> {nueva_accion}"
    guardar_acciones()
    var_ultimo_evento.set(texto)
    print(f">> {texto}")


for fila, color in enumerate(COLORES, start=1):
    tk.Label(frame_config, text=f" {color} ", bg=COLOR_TK[color], fg="white",
             font=("Arial", 10, "bold")).grid(row=fila, column=0, sticky="w", padx=5, pady=3)
    for col, accion in enumerate(ACCIONES, start=1):
        ttk.Radiobutton(frame_config, variable=vars_accion[color], value=accion,
                        command=lambda c=color, a=accion: elegir_accion(c, a)).grid(row=fila, column=col, padx=8, pady=3)
tk.Label(frame_config, text=" AMARILLO ", bg=COLOR_TK["AMARILLO"], fg="black",
         font=("Arial", 10, "bold")).grid(row=4, column=0, sticky="w", padx=5, pady=3)
ttk.Label(frame_config, font=("Arial", 10, "bold"),
          text="Siempre: BIFURCACION -> frena y pregunta que rama tomar").grid(
    row=4, column=1, columnspan=len(ACCIONES), sticky="w", padx=8, pady=3)
ttk.Label(frame_config, font=("Arial", 9), wraplength=560, justify="left",
          text="Frenar 10 s, Retroceder 3 s (siguiendo la cinta) y Cambiar velocidad (la 2 en las rectas): "
               "al elegir una ya asignada se intercambian. "
               "Tomar ruta: toma la ruta seleccionada abajo. Preguntar: el carro frena y pregunta que hacer. "
               "Las marcas van a la DERECHA de la cinta (por donde pasa el sensor de color). "
               "La AMARILLA empieza unos 50 cm antes de donde se abre la V."
          ).grid(row=5, column=0, columnspan=len(ACCIONES) + 1, sticky="w", padx=5, pady=(5, 0))

# ---------------- Ruta en bifurcacion ----------------
frame_bif = ttk.LabelFrame(izquierda, text="Ruta en bifurcacion", padding=8)
frame_bif.pack(fill="x", pady=(0, 6))
ttk.Radiobutton(frame_bif, text="Izquierda", value="IZQUIERDA", variable=var_bifurcacion,
                command=lambda: cambiar_ruta()).pack(side="left", padx=18)
ttk.Radiobutton(frame_bif, text="Derecha", value="DERECHA", variable=var_bifurcacion,
                command=lambda: cambiar_ruta()).pack(side="left", padx=18)
ttk.Label(frame_bif, text="Tomar ahora:").pack(side="left", padx=(20, 4))
ttk.Button(frame_bif, text="< Izquierda", command=lambda: tomar_ruta_ahora("i")).pack(side="left")
ttk.Button(frame_bif, text="Derecha >", command=lambda: tomar_ruta_ahora("d")).pack(side="left", padx=4)

# ---------------- Lectura actual ----------------
frame_color = ttk.LabelFrame(izquierda, text="Lectura actual", padding=8)
frame_color.pack(fill="x")
ttk.Label(frame_color, text="Color detectado:", font=("Arial", 11)).grid(row=0, column=0, sticky="w")
lbl_color = tk.Label(frame_color, textvariable=var_color, font=("Arial", 14, "bold"), width=8, fg="white", bg="#888")
lbl_color.grid(row=0, column=1, sticky="w", padx=10)
barras = {}
for i, lado in enumerate(("Sensor izq", "Sensor der"), start=1):
    ttk.Label(frame_color, text=f"{lado}:").grid(row=i, column=0, sticky="w")
    barras[lado] = ttk.Progressbar(frame_color, maximum=1.0, length=220)
    barras[lado].grid(row=i, column=1, sticky="w", padx=10, pady=1)
ttk.Label(frame_color, textvariable=var_linea, font=("Courier", 10)).grid(row=1, column=2, rowspan=2, sticky="w")

# ---------------- Columna derecha: conteo y estado ----------------
frame_conteo = ttk.LabelFrame(derecha, text="Conteo de segmentos", padding=10)
frame_conteo.pack(fill="x", pady=(0, 6))
for col in range(4):
    frame_conteo.columnconfigure(col, weight=1)
for col, titulo in enumerate(COLORES + ("AMARILLO",)):
    ttk.Label(frame_conteo, text=titulo, font=("Arial", 11, "bold")).grid(row=0, column=col, padx=8, pady=(0, 4))
for col, variable in enumerate((var_rojos, var_verdes, var_azules, var_amarillos)):
    ttk.Label(frame_conteo, textvariable=variable, font=("Arial", 24, "bold")).grid(row=1, column=col, padx=8, pady=2)

frame_diag = ttk.LabelFrame(derecha, text="Estado del sistema", padding=10)
frame_diag.pack(fill="x")
ttk.Label(frame_diag, text="Ultimo evento:").grid(row=0, column=0, sticky="nw", pady=3)
ttk.Label(frame_diag, textvariable=var_ultimo_evento, font=("Arial", 10, "bold"), wraplength=300).grid(
    row=0, column=1, sticky="w", padx=(8, 0), pady=3)
ttk.Label(frame_diag, text="Ultimo comando:").grid(row=1, column=0, sticky="w", pady=3)
ttk.Label(frame_diag, textvariable=var_ultimo_comando, font=("Arial", 10, "bold")).grid(
    row=1, column=1, sticky="w", padx=(8, 0), pady=3)
ttk.Separator(frame_diag, orient="horizontal").grid(row=2, column=0, columnspan=2, sticky="ew", pady=8)
ttk.Label(frame_diag, text="Ruta seleccionada:", font=("Arial", 10, "bold")).grid(row=3, column=0, sticky="w", pady=3)
ttk.Label(frame_diag, textvariable=var_bifurcacion, font=("Arial", 10, "bold")).grid(
    row=3, column=1, sticky="w", padx=(8, 0), pady=3)
ttk.Label(frame_diag, wraplength=340,
          text="Se usa cuando un color con 'Tomar ruta' marca la bifurcacion, al responder una pregunta, "
               "o cuando la camara avisa (avisar_bifurcacion en pi_conducir.py).").grid(
    row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
lbl_fin = ttk.Label(frame_diag, text="", foreground="#444", wraplength=340, justify="left")
lbl_fin.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))


# ------------------------------------------------------------
# LOGICA
# ------------------------------------------------------------
def guardar_acciones():
    for c in COLORES:
        CC.ACCION_COLOR[c] = CODIGO[config_acciones[c]]
    CC.guardar()                     # queda en colores_guardados.json para la proxima vez


def pedir_start():
    if estado.get("corriendo"):
        return
    if estado.get("calibrando"):
        messagebox.showinfo("Calibrando", "Cierra primero la ventana de calibrar.")
        return
    if ventana_ajustes is not None:
        ventana_ajustes.soltar_puerto()      # la corrida abre el puerto; los ajustes pasan por ella
    guardar_acciones()
    args = [var_conductor.get(), "--rama", "izq" if var_bifurcacion.get() == "IZQUIERDA" else "der", "--silencio"]
    if var_simulador.get():
        args += ["--simulado", "--tiempo-real", "--pista", "foto", "--colores-sim", "--semilla", "3"]   # 3 = pista completa con 3 V
    a = PC.crear_parser().parse_args(args)
    estado.update(corriendo=True, fin=None, falla=None, pregunta=None, evento=None)
    for k in ("t", "izq"):
        estado.pop(k, None)
    lbl_fin.config(text="")
    var_ultimo_comando.set("START")
    var_ultimo_evento.set("Recorrido iniciado")
    var_estado_com.set("Simulador" if var_simulador.get() else "Conectando con el ESP32 por USB...")
    velocidad = var_velocidad.get()

    def correr():
        try:
            if velocidad == 2:
                PC.enviar_orden("v2")
            PC.correr(a, interfaz=Preguntador(), estado=estado)
        except BaseException as e:              # incluye SystemExit (por ejemplo, falta la tabla)
            estado["falla"] = str(e) or e.__class__.__name__
        finally:
            estado["corriendo"] = False

    threading.Thread(target=correr, daemon=True).start()
    actualizar_botones()


def pedir_stop():
    PC.enviar_orden("p")
    if estado.get("pregunta"):
        respuestas.put("parar")
    var_ultimo_comando.set("STOP")


def cambiar_ruta():
    if estado.get("corriendo"):
        PC.enviar_orden("ri" if var_bifurcacion.get() == "IZQUIERDA" else "rd")
        var_ultimo_comando.set(f"Ruta {var_bifurcacion.get()}")


def tomar_ruta_ahora(tecla):
    if estado.get("corriendo"):
        var_bifurcacion.set("IZQUIERDA" if tecla == "i" else "DERECHA")
        PC.enviar_orden(tecla)
        var_ultimo_comando.set(f"Tomar ruta {var_bifurcacion.get()}")


def cambiar_velocidad():
    if estado.get("corriendo"):
        PC.enviar_orden(f"v{var_velocidad.get()}")
        var_ultimo_comando.set(f"Velocidad {var_velocidad.get()}")


btn_start.config(command=pedir_start)
btn_stop.config(command=pedir_stop)


def actualizar_botones():
    if estado.get("corriendo"):
        btn_start.state(["disabled"]); btn_stop.state(["!disabled"]); combo_conductor.state(["disabled"])
        btn_calibrar.state(["disabled"]); btn_cal_cinta.state(["disabled"])
    else:
        btn_start.state(["disabled" if estado.get("calibrando") else "!disabled"]); btn_stop.state(["disabled"])
        combo_conductor.state(["!disabled"]); btn_calibrar.state(["!disabled"]); btn_cal_cinta.state(["!disabled"])


# ---------------- Calibrar el SENSOR DE COLOR (TCS3200) ----------------
QUE_PONER = {
    "NEGRO": "la cinta negra",
    "BLANCO": "el piso blanco",
    "ROJO": "una marca roja",
    "VERDE": "una marca verde",
    "AZUL": "una marca azul",
    "AMARILLO": "una marca amarilla (bifurcacion)",
}


class VentanaCalibrarColor:
    """Calibra el sensor de color del ESP32 (no los sensores de la cinta). Con el carro DETENIDO:
    se pone el sensor de color sobre cada color y se presiona 'Medir'. El ESP32 lo guarda."""

    def __init__(self):
        self.v = tk.Toplevel(root)
        self.v.title("Calibrar sensor de color")
        self.v.transient(root)
        self.ordenes = queue.Queue(); self.mensajes = queue.Queue()
        self.valores = {}; self.vivo = True; self.esperando = None; self._pedir_tabla_en = None
        estado["calibrando"] = True

        tk.Label(self.v, text="Calibrar el SENSOR DE COLOR", font=("Arial", 15, "bold")).pack(padx=14, pady=(10, 2))
        tk.Label(self.v, font=("Arial", 10), justify="left", wraplength=560,
                 text="Es el sensor de color (TCS3200), no los de la cinta. Con el carro quieto, pon el sensor de "
                      "color ENCIMA de cada cosa (a la altura normal, con las ruedas en el piso) y presiona Medir. "
                      "Queda guardado en el ESP32. Si la pista no tiene algun color, dejalo sin medir."
                 ).pack(padx=14, pady=(0, 8))
        self.var_com = tk.StringVar(value="Conectando con el ESP32 por USB...")
        tk.Label(self.v, textvariable=self.var_com, fg="#555").pack()

        tabla = tk.Frame(self.v); tabla.pack(padx=14, pady=8)
        self.lbl_valor = {}; self.btn_medir = {}
        for i, nombre in enumerate(TODOS_LOS_COLORES):
            if nombre == "NEGRO":
                continue                       # el negro ya no se usa: el sensor solo busca colores
            tk.Label(tabla, text=" FONDO " if nombre == "BLANCO" else f" {nombre} ", width=10,
                     bg=COLOR_TK.get(nombre, "#888"),
                     fg=TEXTO_TK.get(nombre, "white"), font=("Arial", 10, "bold")).grid(row=i, column=0, pady=3)
            tk.Label(tabla, text=f"sensor sobre {QUE_PONER[nombre]}", anchor="w", width=30).grid(row=i, column=1, padx=6)
            self.lbl_valor[i] = tk.Label(tabla, text="-", font=("Courier", 10), width=26, anchor="w")
            self.lbl_valor[i].grid(row=i, column=2, padx=6)
            b = tk.Button(tabla, text="Medir", width=8, state="disabled", command=lambda i=i: self.medir(i))
            b.grid(row=i, column=3, padx=4); self.btn_medir[i] = b

        fila = tk.Frame(self.v); fila.pack(pady=(4, 2))
        tk.Label(fila, text="El sensor ve ahora:", font=("Arial", 11)).pack(side="left")
        self.lbl_vivo = tk.Label(fila, text="-", width=10, font=("Arial", 13, "bold"), bg="#888", fg="white")
        self.lbl_vivo.pack(side="left", padx=8)
        self.var_revision = tk.StringVar(value="")
        tk.Label(self.v, textvariable=self.var_revision, wraplength=560, justify="left").pack(padx=14, pady=(4, 4))
        botones = tk.Frame(self.v); botones.pack(pady=(4, 12))
        tk.Button(botones, text="Volver a la tabla de fabrica", command=self.fabrica).pack(side="left", padx=6)
        tk.Button(botones, text="Cerrar", width=10, command=self.cerrar).pack(side="left", padx=6)
        self.v.protocol("WM_DELETE_WINDOW", self.cerrar)
        threading.Thread(target=self._hilo, daemon=True).start()
        self.v.after(100, self._refrescar)
        actualizar_botones()

    # --- hilo del puerto serie (no bloquea la ventana) ---
    def _hilo(self):
        try:
            import serial
            from pi_hardware import buscar_puerto
            ser = serial.Serial(buscar_puerto(), C.BAUDIOS, timeout=0.2)
        except Exception as e:
            self.mensajes.put(("error", str(e))); return
        time.sleep(3.0)                  # el ESP32 se reinicia al abrir el puerto
        ser.reset_input_buffer()
        self.mensajes.put(("conectado", ser.port))
        ser.write(b"K,L\n")
        self._pedir_tabla_en = time.monotonic() + 1.5     # si no contesta, se vuelve a pedir
        while self.vivo:
            try:
                ser.write((self.ordenes.get_nowait() + "\n").encode())
            except queue.Empty:
                pass
            if self._pedir_tabla_en and time.monotonic() > self._pedir_tabla_en:
                self._pedir_tabla_en = None
                if not self.valores:
                    ser.write(b"K,L\n")
            try:
                linea = ser.readline().decode("ascii", "ignore").strip()
            except Exception as e:
                self.mensajes.put(("error", str(e))); break
            if linea.startswith("K,") or linea.startswith("S,"):
                self.mensajes.put((linea[0], linea))
        try:
            ser.close()
        except Exception:
            pass

    def _refrescar(self):
        if not self.vivo:
            return
        ultimo_s = None
        while not self.mensajes.empty():
            tipo, dato = self.mensajes.get()
            if tipo == "error":
                self.var_com.set(f"No se pudo hablar con el ESP32: {dato}")
            elif tipo == "conectado":
                self.var_com.set(f"ESP32 conectado ({dato}). Pon el sensor sobre cada color y Medir.")
                for b in self.btn_medir.values():
                    b.config(state="normal")
            elif tipo == "K":
                self._respuesta_k(dato)
            elif tipo == "S":
                ultimo_s = dato
        if ultimo_s:
            p = ultimo_s.split(",")
            if len(p) >= 7:
                c = int(p[3])
                nombre = TODOS_LOS_COLORES[c] if 0 <= c < len(TODOS_LOS_COLORES) else "?"
                self.lbl_vivo.config(text="(nada)" if nombre in NADA else nombre, bg=COLOR_TK.get(nombre, "#888"),
                                     fg=TEXTO_TK.get(nombre, "white"))
            else:
                self.var_com.set("El ESP32 tiene un programa viejo: cargar carrito_esp32.ino")
        self.v.after(100, self._refrescar)

    def _respuesta_k(self, linea):
        p = linea.split(",")
        if p[1] == "ERROR":
            self.var_com.set("El sensor de color no responde: revisar cables (S0 25, S1 26, S2 27, S3 33, OUT 34)")
        elif p[1] == "BORRADA":
            self.var_com.set("Calibracion borrada: el ESP32 usa la tabla de fabrica al reiniciarse.")
        elif p[1].isdigit() and len(p) >= 5:
            i = int(p[1]); self.valores[i] = (float(p[2]), float(p[3]), float(p[4]))
            if i not in self.lbl_valor:
                return
            self.lbl_valor[i].config(text=f"R {p[2]:>5} G {p[3]:>5} B {p[4]:>5}")
            if self.esperando == i:
                self.esperando = None
                self.lbl_valor[i].config(fg="#070")
                for b in self.btn_medir.values():
                    b.config(state="normal")
                self.var_com.set(f"{TODOS_LOS_COLORES[i]} medido y guardado.")
            self._revisar()

    def _revisar(self):
        usados = [1, 2, 3, 4, 5]                # fondo, rojo, verde, azul, amarillo (el negro no se usa)
        if any(i not in self.valores for i in usados):
            return
        from pi_calibrar_color import distancia_tono
        blanco = self.valores[1]
        d, i, j = min((distancia_tono(self.valores[i], self.valores[j], blanco), i, j)
                      for i in usados for j in usados if i < j)
        a, b = TODOS_LOS_COLORES[i], TODOS_LOS_COLORES[j]
        if d < 0.004:
            self.var_revision.set(f"OJO: {a} y {b} quedaron muy parecidos ({d:.4f}); los puede confundir. "
                                  "Vuelve a medir esos dos con el sensor bien centrado.")
        else:
            self.var_revision.set(f"Bien: los colores se distinguen (los mas parecidos son {a} y {b}, {d:.4f}).")

    def medir(self, i):
        self.esperando = i
        for b in self.btn_medir.values():
            b.config(state="disabled")
        self.var_com.set(f"Midiendo {TODOS_LOS_COLORES[i]}... (no muevas el carro)")
        self.ordenes.put(f"K,{i}")

    def fabrica(self):
        if messagebox.askyesno("Tabla de fabrica", "¿Borrar la calibracion guardada en el ESP32?", parent=self.v):
            self.ordenes.put("K,B")

    def cerrar(self):
        self.vivo = False
        estado["calibrando"] = False
        self.v.destroy()
        actualizar_botones()


ventana_calibrar = None


def abrir_calibracion():
    global ventana_calibrar
    if estado.get("corriendo"):
        messagebox.showinfo("Carro andando", "Detén el carro antes de calibrar.")
        return
    if var_simulador.get():
        messagebox.showinfo("Simulador", "Para calibrar hay que desmarcar 'Simulador' y tener el ESP32 conectado.")
        return
    if estado.get("calibrando"):
        messagebox.showinfo("Calibrando", "Ya hay una ventana de calibrar abierta."); return
    if ventana_ajustes is not None:
        ventana_ajustes.soltar_puerto()
    ventana_calibrar = VentanaCalibrarColor()


btn_calibrar.config(command=abrir_calibracion)


# ---------------- Calibrar los SENSORES DE CINTA (TCRT5000) ----------------
class VentanaCalibrarCinta:
    """Lo mismo que pi_calibrar.py: blanco 2 s y luego 8 s cruzando la cinta de lado a lado."""

    def __init__(self):
        self.v = tk.Toplevel(root)
        self.v.title("Calibrar sensores de cinta")
        self.v.transient(root)
        estado["calibrando"] = True
        self.esp = None; self.vivo = True; self.ultimo = None
        self.fase = None; self.fin = 0.0; self.datos = []; self.blanco = None; self.cal = None
        try:
            from pi_hardware import Calibracion
            self.cal = Calibracion.cargar()
        except Exception:
            self.cal = None

        tk.Label(self.v, text="Calibrar los SENSORES DE CINTA", font=("Arial", 15, "bold")).pack(padx=14, pady=(10, 2))
        tk.Label(self.v, font=("Arial", 10), justify="left", wraplength=520,
                 text="Son los dos sensores que siguen la cinta negra (no el de color). Con el carro quieto y "
                      "las ruedas en el piso: 1) los dos sensores sobre BLANCO y Medir blanco. 2) Una de dos: "
                      "el carro CENTRADO con los dos sensores sobre la cinta y Medir NEGRO, o el Barrido: "
                      "durante 8 s mueve el carro DESPACIO de lado a lado para que los dos sensores crucen la "
                      "cinta varias veces.").pack(padx=14, pady=(0, 8))
        self.var_com = tk.StringVar(value="Conectando con el ESP32 por USB...")
        tk.Label(self.v, textvariable=self.var_com, fg="#555").pack()
        vivo = tk.Frame(self.v); vivo.pack(pady=8)
        self.barras = {}; self.lbl = {}
        for i, nombre in enumerate(("Sensor izq", "Sensor der")):
            tk.Label(vivo, text=nombre, width=10, anchor="w").grid(row=i, column=0)
            self.barras[i] = ttk.Progressbar(vivo, maximum=1.0, length=260)
            self.barras[i].grid(row=i, column=1, padx=6, pady=2)
            self.lbl[i] = tk.Label(vivo, text="-", font=("Courier", 10), width=16, anchor="w")
            self.lbl[i].grid(row=i, column=2)
        pasos = tk.Frame(self.v); pasos.pack(pady=4)
        self.btn_blanco = tk.Button(pasos, text="1) Medir BLANCO (2 s)", width=22, height=2, state="disabled",
                                    command=self.medir_blanco)
        self.btn_blanco.grid(row=0, column=0, padx=6)
        self.btn_negro = tk.Button(pasos, text="2) Medir NEGRO (2 s)\ncentrado sobre la cinta", width=22,
                                   height=2, state="disabled", command=self.medir_negro)
        self.btn_negro.grid(row=0, column=1, padx=6)
        self.btn_barrido = tk.Button(pasos, text="2) o Barrido de lado a lado (8 s)", width=26, height=2,
                                     state="disabled", command=self.barrido)
        self.btn_barrido.grid(row=0, column=2, padx=6)
        self.var_res = tk.StringVar(value="")
        tk.Label(self.v, textvariable=self.var_res, wraplength=520, justify="left", font=("Arial", 10, "bold")
                 ).pack(padx=14, pady=(6, 4))
        tk.Button(self.v, text="Cerrar", width=10, command=self.cerrar).pack(pady=(2, 12))
        self.v.protocol("WM_DELETE_WINDOW", self.cerrar)
        threading.Thread(target=self._hilo, daemon=True).start()
        self.v.after(100, self._refrescar)
        actualizar_botones()

    def _hilo(self):
        try:
            from pi_hardware import ESP
            self.esp = ESP()
        except Exception as e:
            self.var_com.set(f"No se pudo hablar con el ESP32: {e}"); return
        self.var_com.set(f"ESP32 conectado ({self.esp.puerto}).")
        while self.vivo:
            c = self.esp.esperar_lectura(timeout=1.0)
            if c is None:
                continue
            self.ultimo = c
            if self.fase and time.monotonic() < self.fin:
                self.datos.append(c)
        self.esp.cerrar()

    def _refrescar(self):
        if not self.vivo:
            return
        if self.esp is not None and self.btn_blanco["state"] == "disabled" and self.fase is None:
            self.btn_blanco.config(state="normal")
            if self.blanco:
                self.btn_barrido.config(state="normal"); self.btn_negro.config(state="normal")
        if self.ultimo:
            for i in (0, 1):
                crudo = self.ultimo[i]
                if self.cal is not None:
                    x = self.cal.normalizar(self.ultimo)[i]
                    self.lbl[i].config(text=f"{crudo:4d} -> {x:.2f}")
                else:
                    x = crudo / 4095
                    self.lbl[i].config(text=f"{crudo:4d} (crudo)")
                self.barras[i]["value"] = x
        if self.fase:
            falta = self.fin - time.monotonic()
            if falta > 0:
                que = {"blanco": "Midiendo blanco", "negro": "Midiendo negro (no lo muevas)"}.get(
                    self.fase, "Muevelo de lado a lado")
                self.var_com.set(f"{que}... {falta:.0f} s")
            else:
                self._terminar_fase()
        self.v.after(100, self._refrescar)

    def _empezar(self, fase, segundos):
        self.fase = fase; self.datos = []; self.fin = time.monotonic() + segundos
        self.btn_blanco.config(state="disabled"); self.btn_barrido.config(state="disabled")
        self.btn_negro.config(state="disabled")

    def medir_negro(self):
        self._empezar("negro", 2.0)

    def medir_blanco(self):
        self._empezar("blanco", 2.0)

    def barrido(self):
        self._empezar("barrido", 8.0)

    def _terminar_fase(self):
        fase, datos = self.fase, list(self.datos)
        self.fase = None
        if len(datos) < 10:
            self.var_com.set("Casi no llegaron lecturas. Revisa el cable USB y vuelve a intentar.")
        elif fase == "blanco":
            self.blanco = datos
            izq = sum(d[0] for d in datos) / len(datos); der = sum(d[1] for d in datos) / len(datos)
            self.var_com.set(f"Blanco medido (izq {izq:.0f}, der {der:.0f}). Ahora el barrido.")
        else:
            from pi_calibrar import calcular
            if fase == "negro":                # el carro centrado: el promedio sobre la cinta es el negro
                datos = [(sum(d[0] for d in datos) / len(datos), sum(d[1] for d in datos) / len(datos))]
            cal, avisos = calcular(self.blanco, datos)
            cal.guardar(); self.cal = cal
            d = cal.datos
            texto = (f"Guardado. Blanco: izq {d['izq']['blanco']:.0f}, der {d['der']['blanco']:.0f} | "
                     f"Cinta: izq {d['izq']['negro']:.0f}, der {d['der']['negro']:.0f}.\n"
                     "Comprueba: centrado sobre la cinta las dos barras llenas; fuera de la cinta, vacias.")
            if avisos:
                texto += "\n" + "\n".join(avisos)
            self.var_res.set(texto)
            self.var_com.set("Calibracion de los sensores de cinta lista.")
        self.btn_blanco.config(state="normal")
        if self.blanco:
            self.btn_barrido.config(state="normal"); self.btn_negro.config(state="normal")

    def cerrar(self):
        self.vivo = False
        estado["calibrando"] = False
        self.v.destroy()
        actualizar_botones()


def abrir_calibracion_cinta():
    if estado.get("corriendo"):
        messagebox.showinfo("Carro andando", "Detén el carro antes de calibrar."); return
    if var_simulador.get():
        messagebox.showinfo("Simulador", "Para calibrar hay que desmarcar 'Simulador' y tener el ESP32 conectado."); return
    if estado.get("calibrando"):
        messagebox.showinfo("Calibrando", "Ya hay una ventana de calibrar abierta."); return
    if ventana_ajustes is not None:
        ventana_ajustes.soltar_puerto()
    VentanaCalibrarCinta()


btn_cal_cinta.config(command=abrir_calibracion_cinta)


# ---------------- AJUSTES DEL CARRO (quedan guardados en el ESP32) ----------------
GRUPOS_AJUSTES = [
    ("Velocidad", [("v1", "Velocidad 1 (PWM)", 10), ("v2", "Velocidad 2 (PWM)", 10),
                   ("vr", "Reversa (PWM)", 10), ("eg", "Extra con las ruedas giradas (PWM)", 5)]),
    ("Direccion", [("gd", "Golpe para llegar al tope (%)", 5), ("sd", "Sosten del giro (%)", 5),
                   ("sr", "Sosten a la DERECHA (%)  0 = igual", 5)]),
    ("Arranque", [("ip", "Impulso al arrancar (PWM)  0 = sin impulso", 10), ("im", "Duracion del impulso (ms)", 10)]),
    ("Sensores y direccion (0 = normal, 1 = al reves)",
     [("si", "Sensores de cinta intercambiados", 1), ("di", "Direccion invertida", 1)]),
]


class VentanaAjustes:
    """Como el menu del Monitor Serie del modo solo, pero con botones. Cada cambio se manda al ESP32
    (orden A,clave,valor) y queda guardado ahi. Con el carro andando se manda por la misma conexion."""

    def __init__(self):
        self.v = tk.Toplevel(root)
        self.v.title("Ajustes del carro")
        self.v.transient(root)
        self.valores = {}; self.limites = {}; self.lbl = {}
        self.ordenes = queue.Queue(); self.ui = queue.Queue()
        self.propia = None; self.lock = threading.Lock(); self.vivo = True

        tk.Label(self.v, text="AJUSTES DEL CARRO", font=("Arial", 16, "bold")).pack(padx=14, pady=(10, 0))
        tk.Label(self.v, text="Quedan guardados en el ESP32. Tambien se pueden cambiar con el carro andando.",
                 fg="#555").pack(pady=(0, 6))
        for titulo, filas in GRUPOS_AJUSTES:
            marco = ttk.LabelFrame(self.v, text=titulo, padding=8)
            marco.pack(fill="x", padx=14, pady=4)
            for r, (clave, texto, paso) in enumerate(filas):
                tk.Label(marco, text=texto, width=36, anchor="w").grid(row=r, column=0, pady=2)
                tk.Button(marco, text="-", width=4, font=("Arial", 12, "bold"),
                          command=lambda c=clave, p=paso: self.cambiar(c, -p)).grid(row=r, column=1, padx=2)
                self.lbl[clave] = tk.Label(marco, text="...", width=6, font=("Arial", 13, "bold"))
                self.lbl[clave].grid(row=r, column=2)
                tk.Button(marco, text="+", width=4, font=("Arial", 12, "bold"),
                          command=lambda c=clave, p=paso: self.cambiar(c, p)).grid(row=r, column=3, padx=2)
        marco = ttk.LabelFrame(self.v, text="Probar (con el carro detenido)", padding=8)
        marco.pack(fill="x", padx=14, pady=4)
        tk.Button(marco, text="< Direccion izquierda", width=20,
                  command=lambda: self.probar_direccion(1)).pack(side="left", padx=4)
        tk.Button(marco, text="Direccion derecha >", width=20,
                  command=lambda: self.probar_direccion(-1)).pack(side="left", padx=4)
        tk.Label(marco, text="(1 s al tope: comprueba que llega)", fg="#666").pack(side="left", padx=6)
        self.var_com = tk.StringVar(value="Leyendo los ajustes del ESP32...")
        tk.Label(self.v, textvariable=self.var_com, fg="#555", wraplength=480).pack(pady=(6, 2))
        botones = tk.Frame(self.v); botones.pack(pady=(4, 12))
        tk.Button(botones, text="Valores de fabrica", command=self.fabrica).pack(side="left", padx=6)
        tk.Button(botones, text="Cerrar", width=10, command=self.cerrar).pack(side="left", padx=6)
        self.v.protocol("WM_DELETE_WINDOW", self.cerrar)
        threading.Thread(target=self._hilo, daemon=True).start()
        self.ordenes.put(("A,L", len([1 for _, f in GRUPOS_AJUSTES for _ in f])))
        self.v.after(100, self._refrescar)

    # --- conexion: la de la corrida si el carro anda; si no, una propia ---
    def _conexion(self):
        if estado.get("corriendo"):
            return PC.esp_actual              # None en el simulador o mientras arranca
        if estado.get("calibrando"):
            return None
        if self.propia is None:
            self.ui.put(("info", "Conectando con el ESP32 por USB..."))
            from pi_hardware import ESP
            self.propia = ESP()
        return self.propia

    def soltar_puerto(self):
        with self.lock:
            if self.propia is not None:
                self.propia.cerrar(); self.propia = None

    def _hilo(self):
        while self.vivo:
            try:
                orden, esperadas = self.ordenes.get(timeout=0.2)
            except queue.Empty:
                continue
            with self.lock:
                try:
                    c = self._conexion()
                except Exception as e:
                    self.ui.put(("info", f"No se pudo hablar con el ESP32: {e}")); continue
                if c is None:
                    self.ui.put(("info", "Ahora no hay conexion con el ESP32 (simulador, arrancando o calibrando)."))
                    continue
                if isinstance(orden, tuple):          # prueba de direccion
                    c.enviar_texto(f"M,0,{orden[1]}"); time.sleep(1.0); c.enviar_texto("M,0,0")
                    continue
                recibidas = 0
                for intento in range(2):              # si recien se conecto, el ESP32 puede no escuchar todavia
                    c.enviar_texto(orden)
                    fin = time.monotonic() + 1.5
                    while recibidas < esperadas and time.monotonic() < fin:
                        try:
                            linea = c.mensajes.pop(0)
                        except IndexError:
                            time.sleep(0.03); continue
                        if linea.startswith("A,"):
                            self.ui.put(("A", linea)); recibidas += 1
                    if recibidas:
                        break
                if recibidas < esperadas:
                    self.ui.put(("info", "El ESP32 no respondio. ¿Tiene cargado carrito_esp32.ino nuevo?"))
        self.soltar_puerto()

    def _refrescar(self):
        if not self.vivo:
            return
        while not self.ui.empty():
            tipo, dato = self.ui.get()
            if tipo == "info":
                self.var_com.set(dato)
            else:
                p = dato.split(",")
                if len(p) >= 5 and p[1] in self.lbl:
                    self.valores[p[1]] = int(p[2]); self.limites[p[1]] = (int(p[3]), int(p[4]))
                    self.lbl[p[1]].config(text=p[2], fg="black")
                    self.var_com.set("Listo. Cada cambio queda guardado en el ESP32.")
        self.v.after(100, self._refrescar)

    def cambiar(self, clave, delta):
        if clave not in self.valores:
            return
        lo, hi = self.limites[clave]
        nuevo = min(hi, max(lo, self.valores[clave] + delta))
        if nuevo == self.valores[clave]:
            self.var_com.set(f"Limite: entre {lo} y {hi}."); return
        self.valores[clave] = nuevo
        self.lbl[clave].config(text=str(nuevo), fg="#888")      # gris hasta que el ESP32 confirma
        self.ordenes.put((f"A,{clave},{nuevo}", 1))

    def probar_direccion(self, giro):
        if estado.get("corriendo"):
            self.var_com.set("La prueba de direccion es con el carro detenido."); return
        self.ordenes.put((("prueba", giro), 0))

    def fabrica(self):
        if messagebox.askyesno("Valores de fabrica", "¿Volver todos los ajustes a los de fabrica?", parent=self.v):
            self.ordenes.put(("A,B", len(self.lbl)))

    def cerrar(self):
        global ventana_ajustes
        self.vivo = False
        ventana_ajustes = None
        self.v.destroy()


ventana_ajustes = None


def abrir_ajustes():
    global ventana_ajustes
    if ventana_ajustes is not None:
        ventana_ajustes.v.lift(); return
    ventana_ajustes = VentanaAjustes()


btn_ajustes.config(command=abrir_ajustes)


# ---------------- Ventana de pregunta ----------------
ventana_pregunta = None


def mostrar_pregunta_rama():
    """Marca AMARILLA: el carro esta frenado antes de la bifurcacion."""
    global ventana_pregunta
    v = tk.Toplevel(root)
    v.title("Bifurcacion")
    v.transient(root)
    v.attributes("-topmost", True)
    tk.Label(v, text="BIFURCACION (marca amarilla)", font=("Arial", 16, "bold"), bg=COLOR_TK["AMARILLO"],
             fg="black").pack(fill="x", padx=0, pady=(0, 8), ipady=6)
    tk.Label(v, text="El carro esta frenado. ¿Que rama toma?", font=("Arial", 12)).pack(pady=(0, 8))
    fb = tk.Frame(v); fb.pack(padx=12, pady=(0, 6))
    actual = "izq" if var_bifurcacion.get() == "IZQUIERDA" else "der"

    def elegir(r):
        if r in ("izq", "der"):
            var_bifurcacion.set("IZQUIERDA" if r == "izq" else "DERECHA")
        var_ultimo_comando.set(f"Bifurcacion: {r}")
        respuestas.put(r)
        cerrar_pregunta()

    for col, (texto, r) in enumerate((("<  IZQUIERDA", "izq"), ("DERECHA  >", "der"))):
        tk.Button(fb, text=texto, width=14, height=3, font=("Arial", 14, "bold"),
                  relief="sunken" if r == actual else "raised",
                  command=lambda r=r: elegir(r)).grid(row=0, column=col, padx=6, pady=4)
    tk.Button(v, text="Parar el recorrido", command=lambda: elegir("parar")).pack(pady=(0, 10))
    tk.Label(v, text=f"(la marcada es la ruta seleccionada: {var_bifurcacion.get().lower()})",
             fg="#666").pack(pady=(0, 8))
    v.protocol("WM_DELETE_WINDOW", lambda: elegir(actual))
    root.bell()
    ventana_pregunta = v


def mostrar_pregunta(color, contadores):
    global ventana_pregunta
    if color == "AMARILLO":
        mostrar_pregunta_rama(); return
    v = tk.Toplevel(root)
    v.title("Color detectado")
    v.transient(root)
    v.attributes("-topmost", True)
    tk.Label(v, text=f"Color {color} detectado", font=("Arial", 16, "bold"),
             fg=COLOR_TK.get(color, "#000")).pack(padx=16, pady=(12, 2))
    tk.Label(v, text="El carro esta frenado. ¿Que hago?", font=("Arial", 11)).pack(pady=(0, 8))
    opciones = [("Seguir", "seguir"), ("< Ruta izquierda", "izq"), ("Ruta derecha >", "der"), ("Parar", "parar"),
                ("Frenar un rato", "frenar"), ("Retroceder", "retroceder"), ("Cambiar velocidad", "velocidad")]
    fb = tk.Frame(v); fb.pack(padx=12, pady=(0, 12))

    def elegir(r):
        if r in ("izq", "der"):
            var_bifurcacion.set("IZQUIERDA" if r == "izq" else "DERECHA")
        var_ultimo_comando.set(f"Respuesta: {r}")
        respuestas.put(r)
        cerrar_pregunta()

    for i, (texto, r) in enumerate(opciones):
        tk.Button(fb, text=texto, width=16, height=2, font=("Arial", 11),
                  command=lambda r=r: elegir(r)).grid(row=i // 4, column=i % 4, padx=3, pady=3)
    v.protocol("WM_DELETE_WINDOW", lambda: elegir("seguir"))
    root.bell()
    ventana_pregunta = v


def cerrar_pregunta():
    global ventana_pregunta
    if ventana_pregunta is not None:
        ventana_pregunta.destroy()
        ventana_pregunta = None


# ---------------- Refresco ----------------
_ultima_corrida = {"n": None, "t": -10.0}


def leer_ultima_corrida():
    """Última corrida guardada en registros/numero_corrida.txt (la que escribe pi_conducir); se relee cada 1 s."""
    ahora = time.monotonic()
    if ahora - _ultima_corrida["t"] >= 1.0:
        _ultima_corrida["t"] = ahora
        try:
            with open(os.path.join(C.CARPETA_REGISTROS, "numero_corrida.txt")) as f:
                _ultima_corrida["n"] = int(f.read().strip())
        except (OSError, ValueError):
            _ultima_corrida["n"] = 0
    return _ultima_corrida["n"]


def actualizar_corrida(e):
    if e.get("corriendo") and e.get("corrida"):
        texto = f"Corrida #{e['corrida']}"
    else:
        n = leer_ultima_corrida() or 0
        texto = (f"Última: #{n}   Próxima: #{n + 1}" if n else "Próxima corrida: #1")
    if var_corrida.get() != texto:
        var_corrida.set(texto)


def actualizar_interfaz():
    e = estado
    actualizar_corrida(e)
    aviso = "VELOCIDAD 2" if (e.get("corriendo") and e.get("velocidad") == 2) else ""
    if var_vel_aviso.get() != aviso:
        var_vel_aviso.set(aviso)
    if e.get("falla"):
        var_estado_carro.set("ERROR")
        var_estado_com.set("Error")
        lbl_fin.config(text=e["falla"])
    elif e.get("corriendo"):
        andando = "t" in e
        var_estado_carro.set("EN MOVIMIENTO" if andando else "ARRANCANDO...")
        if andando:
            var_estado_com.set("Simulador" if var_simulador.get() else "ESP32 conectado por USB")
    else:
        var_estado_carro.set("DETENIDO")
        if e.get("fin"):
            lbl_fin.config(text=e["fin"])
            var_ultimo_evento.set("Recorrido terminado")
    if "izq" in e:
        barras["Sensor izq"]["value"] = e["izq"]
        barras["Sensor der"]["value"] = e["der"]
        corrida = f"Corrida #{e['corrida']}   " if e.get("corrida") else ""
        var_linea.set(f"{corrida}t {e.get('t', 0):5.1f} s\n{e.get('accion', '')}"
                      f"{'  PERDIDA' if e.get('perdida') else ''}")
        color = e.get("color", "?")
        var_color.set("(nada)" if color in NADA else color)
        lbl_color.config(bg=COLOR_TK.get(color, "#888"), fg=TEXTO_TK.get(color, "white"))
        r, v, a = e.get("contadores", (0, 0, 0))
        var_rojos.set(str(r)); var_verdes.set(str(v)); var_azules.set(str(a))
        var_amarillos.set(str(e.get("amarillos", 0)))
        rama = "IZQUIERDA" if e.get("rama_elegida", 1) > 0 else "DERECHA"
        if var_bifurcacion.get() != rama:
            var_bifurcacion.set(rama)
    if e.get("evento"):
        var_ultimo_evento.set(e["evento"]); e["evento"] = None
    if e.get("pregunta") and ventana_pregunta is None:
        mostrar_pregunta(*e["pregunta"])
    elif not e.get("pregunta") and ventana_pregunta is not None:
        cerrar_pregunta()
    actualizar_botones()
    root.after(100, actualizar_interfaz)


def cerrar_programa():
    pedir_stop()
    root.after(300, root.destroy)


actualizar_botones()
root.protocol("WM_DELETE_WINDOW", cerrar_programa)
root.after(100, actualizar_interfaz)

if __name__ == "__main__":
    root.mainloop()
