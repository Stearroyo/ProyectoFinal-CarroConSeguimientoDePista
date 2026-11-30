"""Elección de rama en las bifurcaciones en V, versión 2 (para giro poco cerrado: 14°).

Problema con `comun.ConductorConBifurcacion` y las medidas reales: sigue el borde de la cinta del
lado pedido, pero cuando la V se abre (cada rama sale a 22,5°) el carro con 14° de giro no alcanza
a seguir la rama. Los sensores quedan sobre el blanco ENTRE las dos ramas y la regla del borde
("si el de adentro se sale, corregir hacia adentro") lo manda a la rama contraria. Si pierde la
línea, el conductor normal decide con su propia memoria, que no sabe de la rama pedida.

Esta versión, durante `ventana_cm` después del aviso:
  1. Sigue el borde del lado pedido igual que antes, pero RECUERDA qué sensor vio la cinta por
     última vez. Si los dos quedan sobre blanco y el último fue el de afuera, la rama se fue hacia
     afuera: gira hacia el lado pedido (no hacia adentro).
  2. `sesgo`: con el sensor de adentro sobre la cinta y el de afuera sobre blanco, en vez de ir recto
     gira hacia el lado pedido 1 de cada `sesgo` pasos (empuja hacia la rama pedida antes de la V).
  3. `pre_giro_cm`: al llegar a esa distancia antes de la V (estimada con el aviso y la velocidad de
     config_carro.py), gira al tope hacia el lado pedido durante `pre_giro_largo_cm`, para entrar a la
     V ya apuntando a la rama. 0 = desactivado.
  4. Si pierde la línea dentro de la zona de la V (`zona_v_cm` recorridos desde el aviso), gira
     adelante al tope hacia el lado del último sensor que la vio (o siempre hacia la rama pedida, con
     `siempre_pedido`), hasta `busca_cm`. Si no aparece, le pasa el control al conductor normal y, si este
     lo permite (`forzar_lado`), le dice hacia qué lado buscar.

Uso (mismo que ConductorConBifurcacion):
    pol = ConductorBifurcacionV2(crear("predictivo"))
    pol.avisar(1)   # rama izquierda;  -1 = derecha
"""
import config_carro as C
from comun import ACTIONS

ADELANTE = {g: ACTIONS.index((1, g)) for g in (-1, 0, 1)}


class ConductorBifurcacionV2:
    # Valores por defecto = la mejor combinación del barrido con las medidas reales (14,3°, 0,38 m/s)
    def __init__(self, base, ventana_cm=90, busca_cm=10, sesgo=0, pre_giro_cm=0, pre_giro_largo_cm=10,
                 anticipo_cm=None, umbral=0.5, memoria=True, zona_v_cm=45, siempre_pedido=False,
                 estable=6):
        self.base = base
        self.ventana_cm, self.busca_cm, self.sesgo = ventana_cm, busca_cm, sesgo
        self.pre_giro_cm, self.pre_giro_largo_cm = pre_giro_cm, pre_giro_largo_cm
        # distancia a la que avisa la cámara antes de la V (en el simulador, BIF_ANTICIPO)
        self.anticipo_cm = anticipo_cm
        self.umbral, self.memoria = umbral, memoria
        # la búsqueda propia (punto 4) solo vale hasta `zona_v_cm` recorridos después del aviso
        # (None = toda la ventana); después, si pierde la línea, decide el conductor normal
        self.zona_v_cm, self.siempre_pedido = zona_v_cm, siempre_pedido
        # `estable` > 0: después del aviso, deja manejar al conductor normal hasta que lleve esos
        # pasos seguidos viendo la línea (por ejemplo, si todavía está saliendo de una esquina)
        self.estable = estable
        self.reiniciar()

    def reiniciar(self):
        self.lado = 0; self.restante = 0; self.recorrido = 0.0
        self.ultimo_afuera = False      # el último sensor que vio cinta fue el de afuera
        self.n_busca = 0; self.n_paso = 0; self.armado = False; self.n_visto = 0
        if hasattr(self.base, "reiniciar"):
            self.base.reiniciar()

    @property
    def cm_paso(self):
        return 100 * C.V * C.DT

    def avisar(self, lado):
        """lado: 1 = rama izquierda, -1 = rama derecha."""
        self.lado = lado
        self.restante = max(1, round(self.ventana_cm / self.cm_paso))
        self.recorrido = 0.0; self.n_busca = 0; self.n_paso = 0
        self.ultimo_afuera = False
        self.armado = self.estable > 0; self.n_visto = 0
        anticipo = (C.BIF_ANTICIPO * 100) if self.anticipo_cm is None else self.anticipo_cm
        self.pre_desde = anticipo - self.pre_giro_cm          # cm recorridos para empezar el pre-giro
        self.pre_hasta = self.pre_desde + self.pre_giro_largo_cm

    @property
    def activo(self):
        return self.restante > 0

    def _base(self, perc):
        return self.base(perc)

    def __call__(self, perc):
        if self.restante <= 0:
            return self._base(perc)
        if self.armado:                      # esperando a que siga la línea de forma estable
            self.n_visto = 0 if perc.is_lost else self.n_visto + 1
            if self.n_visto < self.estable:
                return self._base(perc)
            self.armado = False
        self.restante -= 1; self.n_paso += 1
        afuera, adentro = (perc.l, perc.r) if self.lado > 0 else (perc.r, perc.l)
        ve_afuera, ve_adentro = afuera >= self.umbral, adentro >= self.umbral
        if not perc.is_lost:
            if ve_afuera and not ve_adentro:
                self.ultimo_afuera = True
            elif ve_adentro and not ve_afuera:
                self.ultimo_afuera = False

        # pre-giro: entrar a la V ya girando hacia la rama pedida
        if self.pre_giro_cm and self.pre_desde <= self.recorrido < self.pre_hasta:
            self.recorrido += self.cm_paso
            return ADELANTE[self.lado]

        if perc.is_lost:
            lado_busca = self.lado if (self.ultimo_afuera or not self.memoria) else -self.lado
            en_zona = self.zona_v_cm is None or self.recorrido <= self.zona_v_cm
            if en_zona and self.siempre_pedido:
                lado_busca = self.lado
            if not en_zona:
                return self._base(perc)
            if self.n_busca * self.cm_paso < self.busca_cm:
                self.n_busca += 1; self.recorrido += self.cm_paso
                return ADELANTE[lado_busca]
            if hasattr(self.base, "forzar_lado"):
                self.base.forzar_lado(lado_busca)
            return self._base(perc)
        self.n_busca = 0

        if ve_afuera:
            giro = self.lado                       # la cinta (la rama) se va hacia afuera
        elif not ve_adentro:
            # los dos sobre blanco (sin estar perdida del todo)
            giro = self.lado if (self.memoria and self.ultimo_afuera) else -self.lado
        elif self.sesgo and self.n_paso % self.sesgo == 0:
            giro = self.lado                       # empujar un poco hacia la rama pedida
        else:
            giro = 0
        self.recorrido += self.cm_paso
        return ADELANTE[giro]
