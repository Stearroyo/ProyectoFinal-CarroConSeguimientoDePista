# ===== Raspberry Pi: maestro I2C =====
# Proyecto carro seguidor de linea - MT7003 - Avance 3
#
# que hace:
#  1. al arrancar le manda al ESP32 el comando 1 (reiniciar contadores)
#  2. cada 50 ms le pide al ESP32 5 bytes: color, rojos, verdes, azules, checksum
#  3. revisa el checksum para saber si el dato llego bien
#  4. imprime el color y los contadores cada vez que algo cambia
#
# la raspberry es el MAESTRO: ella genera el reloj (SCL) y decide cuando se habla.
# el ESP32 es el ESCLAVO en la direccion 0x08, solo responde.
#
# como correrlo:  python3 raspberry_i2c.py      (Ctrl+C para salir)

import time
from smbus2 import SMBus, i2c_msg

BUS = 1               # el I2C de los pines 3 (SDA) y 5 (SCL) es el bus 1
DIR_ESP = 0x08        # direccion del ESP32, tiene que ser la misma que en su codigo
CMD_REINICIAR = 1     # comando para poner los contadores en 0
N_BYTES = 5           # tamaño del paquete que manda el ESP32
PERIODO = 0.05        # cada cuanto preguntamos (segundos)

# los numeros de color son la posicion en refs[] del codigo del ESP32
NOMBRES = {0: "NEGRO", 1: "BLANCO", 2: "ROJO", 3: "VERDE", 4: "AZUL", 255: "?"}


def leer_esp(bus):
    """Pide los 5 bytes al ESP32. Devuelve la lista o None si el checksum no cuadra."""
    # i2c_msg.read hace una lectura "pura": START, direccion+leer, 5 bytes, STOP.
    # no usamos read_i2c_block_data porque esa primero ESCRIBE un byte
    # y el ESP32 lo tomaria como si fuera un comando
    msg = i2c_msg.read(DIR_ESP, N_BYTES)
    bus.i2c_rdwr(msg)
    datos = list(msg)

    # checksum: el XOR de los primeros 4 bytes tiene que dar el byte 5
    xor = 0
    for b in datos[:4]:
        xor ^= b
    if xor != datos[4]:
        return None
    return datos


def main():
    with SMBus(BUS) as bus:
        # 1) reiniciar contadores (write_byte manda 1 solo byte al esclavo)
        try:
            bus.write_byte(DIR_ESP, CMD_REINICIAR)
            print("ESP32 encontrado, contadores reiniciados")
        except OSError:
            print("El ESP32 no responde. Revisar cables (SDA, SCL, GND) y que este encendido")
            return
        time.sleep(0.1)

        ultimo = None   # para imprimir solo cuando algo cambia
        errores = 0

        # 2) preguntar para siempre
        while True:
            try:
                datos = leer_esp(bus)
            except OSError:
                # pasa si se desconecta un cable o el ESP32 se reinicia
                print("sin respuesta del ESP32, reintentando...")
                time.sleep(0.5)
                continue

            if datos is None:
                errores += 1
                print(f"dato corrupto (checksum malo), se ignora. total errores: {errores}")
            else:
                color, rojos, verdes, azules, _ = datos
                actual = (color, rojos, verdes, azules)
                if actual != ultimo:
                    nombre = NOMBRES.get(color, f"desconocido({color})")
                    print(f"color: {nombre:7s} | rojos={rojos} verdes={verdes} azules={azules}")
                    ultimo = actual

            time.sleep(PERIODO)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nfin")
