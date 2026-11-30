"""Interfaz para las decisiones del carro cuando detecta un color.

pi_conducir.py llama a `interfaz.preguntar(color, contadores)` con el carro frenado y espera
la respuesta. Las respuestas posibles son:
    "seguir", "parar", "izq", "der", "frenar", "retroceder", "velocidad"

- InterfazTerminal: pregunta en la terminal (teclado). Es la que se usa por defecto.
- InterfazAuto:     responde sola (para probar en el simulador).

Para usar la interfaz gráfica del proyecto (tkinter), basta con una clase que tenga el mismo
método `preguntar(color, contadores)` y devuelva una de esas palabras; por ejemplo, que abra
un cuadro con botones y espere el clic. Después se pasa a pi_conducir en vez de InterfazTerminal.
"""
import queue

OPCIONES = {
    "": "seguir", "s": "seguir", "seguir": "seguir",
    "p": "parar", "parar": "parar",
    "i": "izq", "izq": "izq",
    "d": "der", "der": "der",
    "f": "frenar", "frenar": "frenar",
    "r": "retroceder", "retroceder": "retroceder",
    "v": "velocidad", "velocidad": "velocidad",
}


class InterfazTerminal:
    """Lee las respuestas de la cola del teclado de pi_conducir (para no competir por la terminal)."""

    def __init__(self, cola_teclado):
        self.cola = cola_teclado

    def preguntar_rama(self, contadores, sugerida):
        """Marca AMARILLA: el carro está frenado antes de la bifurcación. Devuelve 'izq', 'der' o 'parar'."""
        defecto = "izq" if sugerida > 0 else "der"
        print(f"\n\n*** AMARILLO: BIFURCACIÓN. Carro frenado. ¿Qué rama? ***")
        print(f"    i = izquierda | d = derecha | p = parar | Enter = {'izquierda' if defecto == 'izq' else 'derecha'}")
        while True:
            try:
                texto = self.cola.get(timeout=0.5).strip().lower()
            except queue.Empty:
                continue
            r = {"": defecto, "i": "izq", "izq": "izq", "d": "der", "der": "der", "p": "parar", "parar": "parar"}.get(texto)
            if r:
                print(f"    -> {r}")
                return r
            print("    opción no válida")

    def preguntar(self, color, contadores):
        r, v, a = contadores
        print(f"\n\n*** Color {color} detectado (segmentos: rojo {r}, verde {v}, azul {a}). Carro frenado. ***")
        print("    Enter = seguir | p = parar | i = rama izquierda | d = rama derecha |"
              " f = frenar un rato | r = retroceder | v = cambiar velocidad")
        while True:
            try:
                texto = self.cola.get(timeout=0.5).strip().lower()
            except queue.Empty:
                continue
            if texto in OPCIONES:
                print(f"    -> {OPCIONES[texto]}")
                return OPCIONES[texto]
            print("    opción no válida")


class InterfazAuto:
    """Responde sola: `responder(color, contadores)` devuelve la respuesta."""

    def __init__(self, responder):
        self.responder = responder

    def preguntar(self, color, contadores):
        return self.responder(color, contadores)
