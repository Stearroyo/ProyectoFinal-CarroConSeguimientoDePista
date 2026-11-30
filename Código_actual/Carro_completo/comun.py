"""Partes que deben ser IDÉNTICAS en el simulador y en el carro real:
las acciones, el cálculo del estado y los conductores (regla y tabla).

Si cambias algo aquí, cambia para los dos lados a la vez, que es lo que queremos.
"""

# 6 acciones: (dirección, giro). dirección 1=adelante, -1=atrás.
# giro 1=izquierda, 0=centro, -1=derecha
ACTIONS = [(d, s) for d in (1, -1) for s in (-1, 0, 1)]
NOMBRES = ["adelante-der", "adelante-centro", "adelante-izq",
           "atras-der", "atras-centro", "atras-izq"]
NA = len(ACTIONS)            # 6 acciones
NS = 7 * 3 * NA              # 126 estados
ACCION_INICIAL = ACTIONS.index((1, 0))   # adelante con ruedas al centro

CORTES = (-0.4, -0.1, 0.1, 0.4)   # niveles del error
UMBRAL_PERDIDA = 0.1              # ambos sensores por debajo -> línea perdida
UMBRAL_LADO = 0.1                 # |error| mínimo para recordar de qué lado iba la línea
UMBRAL_TENDENCIA = 0.03           # cambio mínimo del error para decir que baja o sube

# Versión 2 del estado: con la línea perdida, la tendencia no dice nada (ambos sensores ~0),
# así que en esos estados se reemplaza por cuántos pasos lleva perdida: <=CORTES_PERDIDA[0],
# <=CORTES_PERDIDA[1], o más. Le da memoria a la tabla para maniobras en esquinas cerradas.
# Mismo tamaño (126 estados). Versión 1 = la del plan original.
VERSION_ESTADO = 2
CORTES_PERDIDA = (4, 12)


class Percepcion:
    """Convierte las lecturas (0 a 1) de los dos sensores en el número de estado.

    Uso, en cada paso:
        perc.actualizar(izq, der, ultima_accion)
        s = perc.estado()
    """

    def __init__(self, version=VERSION_ESTADO):
        self.version = version
        self.reiniciar(0.0, 0.0)

    def reiniciar(self, izq, der, ultima_accion=ACCION_INICIAL):
        self.side = 1                 # último lado donde se vio la línea (1=izq, -1=der)
        self.last_a = ultima_accion
        self.n_lost = 0               # pasos seguidos sin ver la línea
        self._medir(izq, der)
        self.e_prev = self.e

    def _medir(self, izq, der):
        self.l, self.r = izq, der
        self.is_lost = izq < UMBRAL_PERDIDA and der < UMBRAL_PERDIDA
        self.n_lost = self.n_lost + 1 if self.is_lost else 0
        self.e = izq - der            # e > 0: la línea está a la izquierda
        if not self.is_lost and abs(self.e) > UMBRAL_LADO:
            self.side = 1 if self.e > 0 else -1

    def actualizar(self, izq, der, ultima_accion):
        self.e_prev = self.e
        self._medir(izq, der)
        self.last_a = ultima_accion

    def estado(self):
        if self.is_lost:
            p = 5 if self.side > 0 else 6
        else:
            p = sum(self.e >= c for c in CORTES)          # 0..4, igual que np.digitize
        if self.is_lost and self.version >= 2:
            n = self.n_lost
            tr = 0 if n <= CORTES_PERDIDA[0] else (1 if n <= CORTES_PERDIDA[1] else 2)
        else:
            de = self.e - self.e_prev
            tr = 0 if de < -UMBRAL_TENDENCIA else (2 if de > UMBRAL_TENDENCIA else 1)
        return (p * 3 + tr) * NA + self.last_a


# ----------------------------------------------------------------------
#  Conductores. Todos reciben la Percepcion y devuelven el índice de acción.
# ----------------------------------------------------------------------
def giro_hacia_linea(perc):
    if perc.is_lost:
        return perc.side
    return 1 if perc.e > 0.1 else (-1 if perc.e < -0.1 else 0)


def conductor_adelante(perc):
    """Solo adelante, girando hacia la línea."""
    return ACTIONS.index((1, giro_hacia_linea(perc)))


def conductor_regla(perc):
    """Regla de 3 tiempos: con línea, avanzar girando hacia ella.
    Sin línea, retroceder con las ruedas al lado contrario de donde se vio."""
    if perc.is_lost:
        return ACTIONS.index((-1, -perc.side))
    return ACTIONS.index((1, giro_hacia_linea(perc)))


def conductor_tabla(Q):
    """Elige la acción con mayor valor en la tabla Q entrenada."""
    def elegir(perc):
        fila = Q[perc.estado()]
        return int(max(range(NA), key=lambda a: fila[a]))
    return elegir


CONDUCTORES = {"adelante": conductor_adelante, "regla": conductor_regla}


class ConductorConBifurcacion:
    """Envuelve a cualquier conductor (regla o tabla) para elegir rama en una bifurcación en V.

    Cuando llega el aviso (en el carro: la cámara; en el simulador: un aviso un poco antes
    de la V), durante `pasos` sigue el BORDE de la cinta del lado pedido:
      - lado izquierdo: quiere el sensor izquierdo fuera de la cinta y el derecho encima.
        Si el izquierdo ve cinta -> girar a la izquierda; si el derecho la está perdiendo ->
        girar a la derecha; si no, recto. Al abrirse la V, ese borde se va por la rama izquierda.
      - lado derecho: lo mismo al revés.
    Si se pierde la línea, decide el conductor normal (por ejemplo, retroceder)."""

    def __init__(self, base, pasos):
        self.base = base; self.pasos = pasos
        self.reiniciar()

    def reiniciar(self):
        self.lado = 0; self.restante = 0
        if hasattr(self.base, "reiniciar"):      # conductores con memoria (p. ej. el predictivo)
            self.base.reiniciar()

    def avisar(self, lado):
        """lado: 1 = rama izquierda, -1 = rama derecha."""
        self.lado = lado; self.restante = self.pasos

    @property
    def activo(self):
        return self.restante > 0

    def __call__(self, perc):
        if self.restante <= 0 or perc.is_lost:
            if self.restante > 0: self.restante -= 1
            return self.base(perc)
        self.restante -= 1
        afuera, adentro = (perc.l, perc.r) if self.lado > 0 else (perc.r, perc.l)
        if afuera >= 0.5:
            giro = self.lado            # la cinta sigue hacia afuera: girar hacia el lado pedido
        elif adentro < 0.5:
            giro = -self.lado           # se está saliendo por el borde: corregir hacia adentro
        else:
            giro = 0
        return ACTIONS.index((1, giro))
