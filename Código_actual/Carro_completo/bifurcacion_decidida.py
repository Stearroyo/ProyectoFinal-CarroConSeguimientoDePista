"""Elección de rama en las bifurcaciones en V: maniobra DECIDIDA (carro real, 29/11/2026).

En la pista la marca AMARILLA se pone de modo que, cuando el sensor de color la ve y el carro frena,
los sensores de la cinta ya están en la V; muchas veces quedan EN EL HUECO BLANCO entre las dos ramas.
Seguir el borde de la cinta desde ahí no sirve (la rama que queda debajo suele ser la equivocada).

Versión 2 (después de la primera prueba en la pista real): la versión 1 avanzaba 15 pasos al tope sin
mirar los sensores; en la pista se pasaba de la rama pedida, la perdía y el conductor normal terminaba
retrocediendo hasta el tronco y yéndose por la otra rama. Ahora, al responder la rama (carro detenido):

  0. Si los sensores no ven la cinta (en el hueco de la V): REVERSA RECTA hasta verla (`buscar_atras`
     pasos como máximo). La cinta está detrás: el carro acaba de pasar por ella.
  1. REVERSA `reversa` pasos con la nariz hacia el lado pedido (`giro_reversa` = 1: ruedas al lado
     contrario; 0: recto).
  2. ADELANTE al tope hacia el lado pedido al menos `avance_min` pasos y como mucho `avance` pasos; si
     `cortar` = 1, deja de forzar en cuanto la cinta queda en la posición del borde pedido (sensor de
     afuera sobre blanco y el de adentro sobre la cinta) y pasa al paso 3.
  3. Sigue el BORDE de la cinta del lado pedido hasta completar `ventana` pasos. Si pierde la cinta,
     la busca hacia el lado del ÚLTIMO SENSOR QUE LA VIO (con `memoria` = 1): adelante girando hacia ese
     lado hasta `busca` pasos y después reversa con la nariz hacia ese lado hasta `busca_atras` pasos.
     Así no deja que el conductor normal se vaya a buscar la otra rama.
  `comprometido` = 1 (pedido en la pista real: "tiene que comprometerse con la ruta"): durante toda la
     maniobra NUNCA gira hacia el lado contrario. Si la cinta se le corre hacia adentro va recto (no
     "corrige hacia el centro", que lo devolvía al tronco y a la otra rama) y si la pierde la busca hacia la
     rama pedida.
Al terminar, le dice al conductor normal hacia qué lado estaba la cinta (forzar_lado) y lo deja seguir.

Los valores por defecto salen de entrenar_bifurcacion.py (el simulador con la V como en la pista real).

Uso (igual que ConductorConBifurcacion):
    pol = ConductorBifurcacionDecidida(crear("predictivo"))
    pol.avisar(1)   # rama izquierda;  -1 = derecha
"""
from comun import ACTIONS

ADELANTE = {g: ACTIONS.index((1, g)) for g in (-1, 0, 1)}
ATRAS = {g: ACTIONS.index((-1, g)) for g in (-1, 0, 1)}

# entrenar_bifurcacion.py --fuerte (29/11/2026, ~150.000 bifurcaciones; ver pruebas_bifurcacion_fuerte_v2/RESUMEN.md).
# En 2000 pistas nuevas: rama pedida 87 % (izquierda 89 %, derecha 85 %) y completa 91 % de las pistas.
# Seguir el borde (la vieja): 52 % (54 % / 50 %). Se eligió el mejor equilibrio entre acertar y completar
# (otras aciertan 90-93 % pero completan solo 50-85 %).
PARAMETROS = dict(buscar_atras=33, reversa=11, giro_reversa=1, avance_min=1, avance=15, cortar=0, ventana=42,
                  busca=3, busca_atras=13, memoria=1, umbral=0.36, comprometido=1, atras_recto=0)


class ConductorBifurcacionDecidida:
    def __init__(self, base, **cambios):
        p = dict(PARAMETROS)
        p.update({k: v for k, v in cambios.items() if v is not None and k in PARAMETROS})
        self.base = base
        for k, v in p.items():
            setattr(self, k, v)
        self.reiniciar()

    def reiniciar(self):
        self.lado = 0; self.fase = None; self.n = 0; self.n_fase = 0; self.ultimo = 0
        self.perdido = 0
        if hasattr(self.base, "reiniciar"):
            self.base.reiniciar()

    def avisar(self, lado):
        """lado: 1 = rama izquierda, -1 = rama derecha. Empieza la maniobra."""
        self.lado = lado; self.fase = "buscar_atras"; self.n = 0; self.n_fase = 0
        self.ultimo = lado; self.perdido = 0

    @property
    def activo(self):
        return self.fase is not None

    def _cambiar(self, fase):
        self.fase = fase; self.n_fase = 1

    def _terminar(self):
        self.fase = None
        if hasattr(self.base, "forzar_lado"):      # que el conductor normal busque del lado correcto
            self.base.forzar_lado(self.lado if self.comprometido else self.ultimo)

    def __call__(self, perc):
        if self.fase is None:
            return self.base(perc)
        lado = self.lado
        self.n += 1; self.n_fase += 1
        ve_l, ve_r = perc.l >= self.umbral, perc.r >= self.umbral
        if ve_l != ve_r:                            # memoria: qué sensor vio la cinta por última vez
            self.ultimo = 1 if ve_l else -1
        afuera, adentro = (perc.l, perc.r) if lado > 0 else (perc.r, perc.l)

        if self.fase == "buscar_atras":             # 0) en el hueco de la V: atrás recto hasta verla
            if not perc.is_lost or self.n_fase > self.buscar_atras:
                self._cambiar("reversa")
            else:
                return ATRAS[0]
        if self.fase == "reversa":                  # 1) nariz hacia el lado pedido
            if self.n_fase > self.reversa:
                self._cambiar("atras_recto")
            else:
                return ATRAS[-lado if self.giro_reversa else 0]
        if self.fase == "atras_recto":              # 1b) enderezar y un poco más atrás (como al manejar)
            if self.n_fase > self.atras_recto:
                self._cambiar("avance")
            else:
                return ATRAS[0]
        if self.fase == "avance":                   # 2) entrar apuntando a la rama pedida
            en_borde = afuera < self.umbral <= adentro
            if self.n_fase > self.avance or (self.cortar and self.n_fase > self.avance_min and en_borde):
                self._cambiar("borde")
            else:
                return ADELANTE[lado]
        if self.fase == "borde":                    # 3) seguir el borde del lado pedido
            if self.n >= self.ventana and not perc.is_lost:
                self._terminar()
                return self.base(perc)
            if perc.is_lost:
                self.perdido += 1
                hacia = lado if self.comprometido else (self.ultimo if self.memoria else lado)
                if self.perdido <= self.busca:
                    return ADELANTE[hacia]
                if self.perdido <= self.busca + self.busca_atras:
                    return ATRAS[-hacia]            # nariz hacia donde se vio la cinta
                self._terminar()
                return self.base(perc)
            self.perdido = 0
            if afuera >= self.umbral:
                giro = lado             # la cinta sigue hacia afuera: girar hacia el lado pedido
            elif adentro < self.umbral:
                giro = 0 if self.comprometido else -lado   # comprometido: nunca hacia el otro lado
            else:
                giro = 0
            return ADELANTE[giro]
        return self.base(perc)
