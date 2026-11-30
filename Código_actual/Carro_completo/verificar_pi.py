"""Revisa que todo esté listo en la Raspberry Pi antes de usar el carro.

    python3 verificar_pi.py

Revisa: versión de Python, librerías, el puerto USB del ESP32, los permisos, que el ESP32
tenga cargado el programa correcto (carrito_esp32.ino) y la calibración de los sensores.
No mueve los motores.
"""
import glob
import os
import sys
import time

OK, MAL, OJO = "  [OK]   ", "  [FALLA]", "  [OJO]  "
problemas = 0


def falla(texto, como_arreglar):
    global problemas
    problemas += 1
    print(f"{MAL} {texto}\n          -> {como_arreglar}")


print("\n=== Verificación del carro en la Raspberry Pi ===\n")

# 1) Python
v = sys.version_info
if v >= (3, 9):
    print(f"{OK} Python {v.major}.{v.minor}")
else:
    falla(f"Python {v.major}.{v.minor} es muy viejo", "Usar Raspberry Pi OS actualizado (Python 3.9 o más).")

# 2) Librerías
try:
    import serial  # noqa: F401
    print(f"{OK} pyserial instalado")
except ImportError:
    falla("Falta pyserial", "sudo apt install python3-serial")
try:
    import tkinter  # noqa: F401
    print(f"{OK} tkinter instalado (para la interfaz)")
except ImportError:
    falla("Falta tkinter", "sudo apt install python3-tk")
try:
    import numpy  # noqa: F401
    print(f"{OK} numpy instalado")
except ImportError:
    print(f"{OJO} Falta numpy: solo se necesita para el conductor 'tabla' y el simulador "
          "(sudo apt install python3-numpy)")

# 3) Archivos del proyecto
aqui = os.path.dirname(os.path.abspath(__file__))
faltan = [f for f in ("interfaz_carro.py", "pi_conducir.py", "pi_hardware.py", "comun.py", "config_carro.py",
                      "config_colores.py", "conductor_predictivo.py", "interfaz.py")
          if not os.path.exists(os.path.join(aqui, f))]
if faltan:
    falla(f"Faltan archivos: {', '.join(faltan)}", "Copiar la carpeta completa del proyecto.")
else:
    print(f"{OK} Archivos del proyecto completos")

# 4) Puerto USB del ESP32
sys.path.insert(0, aqui)
try:
    import config_carro as C
    puerto_cfg = C.PUERTO_SERIAL
except Exception:
    puerto_cfg = None
puerto_cfg = os.environ.get("CARRITO_PUERTO") or puerto_cfg      # para probar en otra compu
puertos = [puerto_cfg] if puerto_cfg else sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
if not puertos:
    falla("No aparece el ESP32 en ningún puerto USB (/dev/ttyUSB* o /dev/ttyACM*)",
          "Conectar el ESP32 a un USB de la Pi con un cable de DATOS (algunos cables solo cargan). "
          "Revisar con: ls /dev/tty*")
    puerto = None
else:
    puerto = puertos[0]
    print(f"{OK} ESP32 en {puerto}" + (f" (hay más: {', '.join(puertos[1:])})" if len(puertos) > 1 else ""))

# 5) Permisos
if puerto:
    if os.access(puerto, os.R_OK | os.W_OK):
        print(f"{OK} Permiso para usar {puerto}")
    else:
        try:
            import grp
            en_dialout = "dialout" in [grp.getgrgid(g).gr_name for g in os.getgroups()]
        except Exception:
            en_dialout = False
        falla(f"Sin permiso para usar {puerto}",
              "sudo usermod -aG dialout $USER   y después REINICIAR la Pi" if not en_dialout
              else "Reiniciar la Pi para que el permiso se aplique.")
        puerto = None

# 6) ¿Qué programa tiene el ESP32?
if puerto:
    try:
        import serial
        s = serial.Serial(puerto, 115200, timeout=0.2)
        time.sleep(2.5)                      # el ESP se reinicia al abrir el puerto
        s.reset_input_buffer()
        fin = time.time() + 2.0; lineas = []
        while time.time() < fin:
            t = s.readline().decode("ascii", "ignore").strip()
            if t:
                lineas.append(t)
        s.close()
        datos = [l for l in lineas if l.startswith("S,")]
        if datos:
            partes = datos[-1].split(",")
            hz = len(datos) / 2.0
            if len(partes) == 8:
                print(f"{OK} El ESP32 tiene carrito_esp32.ino (colores con AMARILLO): {hz:.0f} lecturas por segundo")
                print(f"          última: sensor izq {partes[1]}, der {partes[2]}, color {partes[3]}, "
                      f"segmentos r/v/a/amarillo {partes[4]}/{partes[5]}/{partes[6]}/{partes[7]}")
            elif len(partes) == 7:
                print(f"{OJO} El ESP32 tiene carrito_esp32.ino sin el AMARILLO (bifurcaciones). "
                      "Conviene volver a cargarlo.")
            else:
                print(f"{OJO} El ESP32 tiene una versión vieja de carrito_esp32.ino (sin colores). "
                      "Conviene volver a cargarlo.")
        elif lineas:
            falla("El ESP32 responde, pero con OTRO programa (por ejemplo el del I2C o el de medir)",
                  "Cargar esp32/carrito_esp32/carrito_esp32.ino con Arduino IDE. Recibido: "
                  + " | ".join(lineas[:3])[:150])
        else:
            falla("El ESP32 no manda nada",
                  "Cargar esp32/carrito_esp32/carrito_esp32.ino; revisar que el ESP tenga corriente y que "
                  "nada más (Arduino IDE, otra terminal) esté usando el puerto.")
    except Exception as e:
        falla(f"No se pudo abrir {puerto}: {e}",
              "Cerrar otros programas que usen el puerto (Monitor Serie, otra interfaz) y probar de nuevo.")

# 7) Calibración de los sensores de línea
cal = os.path.join(aqui, getattr(C, "ARCHIVO_CALIBRACION", "calibracion.json")) if "C" in dir() else ""
if cal and os.path.exists(cal):
    print(f"{OK} Calibración de sensores ({os.path.basename(cal)})")
else:
    falla("Falta calibrar los sensores de línea", "python3 pi_calibrar.py   (con el ESP32 conectado)")

# 8) Pantalla para la interfaz
if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
    print(f"{OK} Hay escritorio para la interfaz gráfica")
else:
    print(f"{OJO} No hay escritorio en esta terminal (¿entraste por SSH?). La interfaz se abre desde el "
          "escritorio de la Pi o por Pi Connect (pantalla compartida).")

print()
if problemas:
    print(f"Hay {problemas} problema(s). Arréglalos y vuelve a correr: python3 verificar_pi.py\n")
else:
    print("Todo listo. Abre la interfaz con:  python3 interfaz_carro.py\n")
