"""Acción 'retroceder' del verde: reversa de 3 s SEGUIDOS por el camino por donde vino (01/12/2026, desktop, v14).

Problema (corridas #13 y #18): `pi_conducir.RetrocesoVerde` suma ~3 s de reversa pero EN PEDAZOS (0,9 s atrás ->
adelante -> 0,4 s atrás -> adelante...). En la #18 el verde se contó con el carro cruzando la cinta en diagonal
(perdido): al retroceder la encontraba, la cruzaba de un sensor al otro en 4 pasos, la perdía, "volvía al último
negro" hacia adelante y repetía. Pedido de la usuaria: la reversa de 3 s tiene que ser SEGUIDA.

Solución: DESHACER los últimos movimientos que ejecutó el carro (mismo giro, sentido contrario), del más nuevo al más
viejo, con la reversa lenta del ESP32 (rl). Como la reversa es más lenta, cada paso adelante se deshace con `razon`
pasos atrás (≈ V / V_REVERSA). Los pasos que ya habían sido en reversa "se descuentan" del camino (el carro ya había
vuelto sobre ese tramo), así el plan es siempre en reversa: nunca avanza durante los 3 s. Como el carro llegó por
encima de la cinta (la venía siguiendo), deshacer el camino lo devuelve sobre ella.
Los sensores solo corrigen: si ve la cinta CENTRADA (|error| < CORRIGE_E) sigue la cinta en reversa
(accion_reversa_siguiendo); si no la ve o la ve en un borde, manda el plan. Si el plan se acaba antes de los 3 s,
sigue en reversa siguiendo la cinta (o hacia el último lado donde la vio).

Misma interfaz que RetrocesoVerde: paso(perc, n, tiempo_acabado=False) -> (accion, lenta, extra) o None para terminar.
`historial`: las últimas ~120 acciones EJECUTADAS (sin pausas de giro ni frenos), de la más vieja a la más nueva,
como (d, g) o (d, g, lenta) con d = 1 adelante, -1 atrás.
"""
import config_carro as C
from comun import ACTIONS

LENTA = 0.8          # fracción de la velocidad de reversa con la reversa lenta (rl); la del simulador realista
RAZON = C.V / C.V_REVERSA   # pasos atrás (reversa normal) por cada paso adelante que se deshace (~1,7)
CORRIGE_E = 0.6      # |error| máximo para decir "ve la cinta centrada" y seguirla en vez del plan
FIN_EXTRA = 0        # pasos de más (en reversa, por el plan) si a los 3 s no ve la cinta (0 = termina justo)
VOLVER_FIN = 0       # al terminar los 3 s sin ver la cinta: pasos de reversa que puede deshacer hacia adelante
                     # hasta donde la vio por última vez (0 = no vuelve; termina y sigue el conductor)
REINICIAR_CONDUCTOR = True   # al terminar, reiniciar el estado del conductor normal (ver al_terminar)
FIN_ADELANTE = 20    # (02/12, v26: 0 -> 20 con FIN_CENTRADA) (01/12 ~19:40, desktop, TAREA v15) al terminar los 3 s SIN ver la cinta: pasos ADELANTE buscándola
                     # (la cinta suele quedar adelante); termina en cuanto la ve. No cuentan en los 3 s. 0 = como antes
FIN_CENTRADA = 1     # (v26, activa para probar; 0 = como la v25) (02/12/2026, laptop, corridas #75-#80: reversa del ROJO) 1 = al terminar los 3 s, si la cinta NO está
                     # CENTRADA (perdida o solo en un borde), avanzar hacia el lado donde se vio (hasta FIN_ADELANTE pasos)
                     # hasta tenerla centrada FIN_CENTRADA_PASOS pasos seguidos; recién ahí sigue el conductor. En 5 de 6
                     # corridas terminaba torcido con la cinta en un borde y el conductor la perdía y se iba para atrás.
FIN_CENTRADA_PASOS = 2
FIN_GIRO = 1         # en esos pasos adelante: 1 = girando hacia el último lado donde la vio, 0 = recto
HISTORIAL_MAX = 120# acciones que guarda pi_conducir para esto (6 s)


def _accion_cinta(perc, paso):
    """Reversa siguiendo la cinta (la misma regla que pi_conducir.accion_reversa_siguiendo, sin importar
    pi_conducir para no crear un import circular)."""
    if perc.is_lost:
        g = -perc.side
    elif abs(perc.e) > 0.3:
        g = (-1 if perc.e > 0 else 1) if paso % 2 == 0 else 0
    else:
        g = 0
    return ACTIONS.index((-1, g))


def armar_plan(historial, razon=RAZON, lenta=LENTA):
    """Lista de giros (g) de los pasos en reversa que deshacen el camino, del primero al último.
    Cada paso adelante (d > 0) se deshace con razon pasos atrás (acumulando fracciones). Los pasos en reversa del
    historial son tramo que el carro ya había vuelto: su largo (en pasos adelante) se descuenta de los pasos adelante
    anteriores a ellos."""
    plan = []; acum = 0.0; deuda = 0.0
    for h in reversed(list(historial)):
        d, g = h[0], h[1]
        lento = len(h) > 2 and h[2]
        if d < 0:                                   # ya había retrocedido: en pasos adelante equivalentes
            deuda += (C.V_REVERSA * (lenta if lento else 1.0)) / C.V
            continue
        if d == 0:
            continue
        if deuda >= 1.0:                            # este paso adelante ya estaba deshecho
            deuda -= 1.0
            continue
        parte = 1.0 - deuda; deuda = 0.0
        acum += parte * razon
        while acum >= 1.0:
            plan.append(g); acum -= 1.0
    return plan


class RetrocesoCamino:
    """Reversa de 3 s seguidos deshaciendo el camino (ver el módulo). Interfaz de pi_conducir.RetrocesoVerde."""
    USA_HISTORIAL = True           # la fábrica recibe el historial de acciones ejecutadas

    def __init__(self, historial=(), razon=None, corrige_e=None, fin_extra=None, volver_fin=None, fin_adelante=None,
                 fin_giro=None, reiniciar=None):
        r = RAZON / LENTA if razon is None else razon       # reversa lenta: más pasos por paso adelante
        self.plan = armar_plan(historial, r)
        self.corrige_e = CORRIGE_E if corrige_e is None else corrige_e
        self.fin_extra = FIN_EXTRA if fin_extra is None else fin_extra
        self.volver_fin = VOLVER_FIN if volver_fin is None else volver_fin
        self.fin_adelante = FIN_ADELANTE if fin_adelante is None else fin_adelante
        self.fin_giro = FIN_GIRO if fin_giro is None else fin_giro
        self.reiniciar = REINICIAR_CONDUCTOR if reiniciar is None else reiniciar
        self.fin_centrada = FIN_CENTRADA
        self.n_centrada = 0        # pasos seguidos con la cinta centrada en la búsqueda del final
        self.adelante = 0          # pasos adelante dados al final (fin_adelante)
        self.dados = []            # giros de los pasos en reversa ya dados
        self.ultimo_visto = None   # cuántos pasos llevaba la última vez que vio la cinta
        self.volver = None         # al terminar sin ver la cinta: giros del regreso hacia adelante
        self.i = 0                 # pasos del plan ya dados
        self.intentos = 0          # (pi_conducir lo lee: aquí nunca "vuelve al último negro")
        self.extra = 0
        self.visto = False

    def paso(self, perc, n, tiempo_acabado=False):
        if not perc.is_lost:
            self.visto = True
            self.ultimo_visto = len(self.dados)
        if tiempo_acabado and self.fin_centrada:      # (02/12) terminar solo con la cinta centrada
            centrada = not perc.is_lost and abs(perc.e) < self.corrige_e
            self.n_centrada = self.n_centrada + 1 if centrada else 0
            if self.n_centrada >= FIN_CENTRADA_PASOS or (centrada and self.adelante == 0):
                return None
            if self.adelante >= self.fin_adelante:
                return None
            self.adelante += 1; self.extra += 1
            return ACTIONS.index((1, 0 if centrada else perc.side)), False, 1
        if tiempo_acabado:
            if not perc.is_lost:
                return None
            if self.extra < self.fin_extra:
                self.extra += 1                     # no la ve: un poco más por el camino (sigue en reversa)
                return self._siguiente(perc, n) + (1,)
            # ya hizo los 3 s seguidos y no la ve: vuelve ADELANTE por donde retrocedió hasta el último lugar
            # donde la vio (como RetrocesoVerde), máx. volver_fin pasos
            if self.volver is None:
                atras = self.dados[self.ultimo_visto:] if self.ultimo_visto is not None else []
                self.volver = [g for g in reversed(atras)][:self.volver_fin]
                self.volver = [g for i, g in enumerate(self.volver) if i % 2 == 0]   # adelante ~2 veces más rápido
            if not self.volver:
                if self.adelante < self.fin_adelante:   # buscarla ADELANTE (la cinta suele quedar adelante)
                    self.adelante += 1; self.extra += 1
                    return ACTIONS.index((1, perc.side if self.fin_giro else 0)), False, 1
                return None
            self.extra += 1
            return ACTIONS.index((1, self.volver.pop(0))), False, 1
        return self._siguiente(perc, n) + (0,)

    def al_terminar(self, conductor, perc):
        """Lo llaman pi_conducir y sim_realista cuando termina la acción, antes de devolverle el mando al conductor.
        El verde pudo cortar al conductor a mitad de una búsqueda (p. ej. en modo 'reversa'): al volver seguía esa
        búsqueda vieja y retrocedía más, alejándose de la cinta (simulador: era la causa principal de las vueltas
        que se perdían justo después del verde). Se reinicia el conductor normal con el lado donde se vio la cinta
        por última vez. No se toca si la maniobra de la V está activa."""
        if not self.reiniciar or getattr(conductor, "activo", False):
            return
        base = getattr(conductor, "base", conductor)
        if hasattr(base, "reiniciar") and hasattr(base, "lado"):
            base.reiniciar()
            base.lado = perc.side

    def _siguiente(self, perc, n):
        g_plan = self.plan[self.i] if self.i < len(self.plan) else None
        self.i += 1
        if not perc.is_lost and abs(perc.e) < self.corrige_e:
            a = _accion_cinta(perc, n)              # la ve centrada: seguirla
        elif g_plan is not None:
            a = ACTIONS.index((-1, g_plan))         # por el camino por donde vino
        else:
            a = _accion_cinta(perc, n)              # se acabó el camino guardado
        self.dados.append(ACTIONS[a][1])
        return a, True
