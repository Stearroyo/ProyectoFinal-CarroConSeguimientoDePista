"""Conductor predictivo: memoria del último lado + maniobra grande y sostenida.

Idea (del usuario): la franja que ven los dos sensores es muy angosta (unos ±2 cm), así que
la regla de 3 tiempos hace muchos microajustes y, en las esquinas cerradas, se queda en un
ciclo adelante/atrás que no gira nada (avanza girando hacia la línea, la pierde, retrocede,
la vuelve a ver "del otro lado" y deshace el giro). Este conductor:

  1. Recuerda cuál fue el último sensor que vio la cinta (lado) y cuándo.
  2. Al perder la línea estima qué tan cerrada es la vuelta con la historia de lecturas:
       - cuántos pasos pasaron desde que iba centrado hasta perderla (pocos = esquina cerrada),
       - si ya iba girando al tope hacia ese lado y aun así se le escapó (vuelta más cerrada
         que el radio de giro del carro),
       - si las dos lecturas cayeron juntas sin que el error se moviera (parece un hueco).
  3. Hace una corrección GRANDE y SOSTENIDA hacia ese lado, sin volver a decidir paso a paso:
       - vuelta suave  -> adelante con las ruedas al tope hacia el lado, hasta verla;
       - vuelta cerrada -> reversa con las ruedas al lado contrario (la nariz gira hacia el lado)
         hasta volver a ver la cinta, y luego adelante al tope hacia el MISMO lado.
         Mientras dura la maniobra el lado no cambia aunque un sensor vea la cinta vieja,
         así cada ida y vuelta suma giro en vez de deshacerlo.
       - hueco -> sigue recto unos pasos antes de girar.
  4. Sale de la maniobra cuando la línea se ve centrada (los dos sensores encima) o cuando la
     ve el sensor del otro lado (ya la cruzó: la sigue normal).

Solo usa lo que da `Percepcion` (lecturas l, r, e, is_lost, last_a). Funciona envuelto en
`ConductorConBifurcacion(pol, pasos)`: si el envoltorio manejó algunos pasos, el conductor lo
nota (la última acción no es la que él eligió) y vuelve a modo seguir.

Uso:
    from conductor_predictivo import crear
    pol = ConductorConBifurcacion(crear("predictivo"), PASOS_BIF)
"""
from collections import deque

from comun import ACTIONS

ADELANTE = {g: ACTIONS.index((1, g)) for g in (-1, 0, 1)}
ATRAS = {g: ACTIONS.index((-1, g)) for g in (-1, 0, 1)}

SEGUIR, HUECO, BUSCAR, REVERSA, GIRAR = "seguir", "hueco", "buscar", "reversa", "girar"


def _signo(x):
    return 1 if x > 0 else (-1 if x < 0 else 0)


class ConductorPredictivo:
    """pol(perc) -> índice de acción, con memoria propia (llamar reiniciar() en cada pista).

    Parámetros (todos en pasos de 0,05 s; con V = 0,2 m/s un paso = 1 cm):
      u_e            zona muerta del error al seguir la línea (como la regla: 0.1)
      kd             predicción al seguir: usa e + kd*(e - e_anterior). 0 = igual que la regla.
                     > 0 suelta el giro antes si el error ya viene bajando (menos zigzag)
      umbral         lectura mínima para decir que un sensor "ve" la cinta
      pasos_agudo    si se perdió en <= estos pasos desde que iba centrado -> esquina cerrada
                     (va directo a reversa). 0 = nunca lo considera cerrado por esto
      pasos_tope     si ya iba >= estos pasos al tope hacia ese lado y se perdió -> cerrada.
                     0 = desactivado
      busqueda       pasos máximos adelante al tope antes de rendirse y retroceder
                     (en vueltas suaves). 0 = siempre retrocede de una vez (como la regla)
      hueco          pasos recto si la pérdida parece un hueco: venía siguiendo la línea al
                     menos `seguir_min` pasos, las dos lecturas cayeron juntas desde centrado
                     y |e| < 0.3 en las últimas 3 lecturas. 0 = desactivado
      extra_reversa  pasos de reversa adicionales después de volver a ver la cinta
      extra_prop     ... más esta fracción de los pasos de reversa que necesitó para verla
                     (idea: si necesitó mucha reversa, la esquina es cerrada y conviene girar más)
      margen_reversa si > 0, la reversa se rinde a los (pasos adelante sin ver + margen) pasos:
                     si al deshacer el camino no la encontró, no la va a encontrar más atrás
      max_reversa    pasos máximos de reversa sin encontrar nada; luego intenta adelante
      salir_otro     pasos seguidos que el sensor del OTRO lado debe ver la cinta (solo) para
                     terminar la maniobra; 0 = solo termina al verla centrada
      max_girar      pasos máximos adelante al tope tras la reversa sin centrarse
      voltear        si > 0: cuando la reversa deshizo los pasos ciegos (+ `voltear` de margen)
                     sin volver a ver la cinta, el lado recordado estaba mal -> cambia de lado
                     y sigue retrocediendo (una vez por maniobra)
      min_reversa    pasos mínimos de cada reversa, aunque la cinta reaparezca antes. Con giro
                     poco cerrado y dirección lenta, las carreras de 1 paso casi no giran
      min_girar      pasos mínimos adelante al tope después de la reversa: si pierde la cinta
                     antes, sigue girando en vez de volver a retroceder
      razon_ciego    pasos de reversa que equivalen a un paso adelante (V / V_REVERSA), para
                     saber cuándo la reversa ya deshizo los pasos ciegos
      salir_girar    cuándo termina el giro sostenido tras la reversa: 0 = solo con la línea
                     centrada (o cruzada); 1 = también en cuanto el sensor del lado la ve;
                     2 = en cuanto cualquier sensor la ve. Con pasos largos (V alta) y giro poco
                     cerrado, 0 deja al carro en un serrucho adelante/atrás también en las rectas
      prep           pasos al final de la reversa (cuando ya reapareció la cinta) retrocediendo con las
                     ruedas ya hacia el lado del avance. El motor de dirección tarda ~4 pasos de tope
                     a tope: sin esto, el primer avance se hace con las ruedas al lado contrario
                     y empeora el rumbo (serrucho que casi no gira)
      prep_max       solo prepara si la reversa necesitó <= estos pasos para volver a ver la cinta
                     (el serrucho de las rectas); en las esquinas la reversa es más larga
      escalar        MANIOBRA DECIDIDA: si lleva >= `escalar` ciclos reversa -> adelante seguidos sin
                     volver a seguir la línea (no está avanzando), la siguiente reversa dura al menos
                     `rev_fuerte` pasos y el siguiente avance al tope al menos `girar_fuerte` pasos,
                     aunque la cinta aparezca o se pierda antes. Con motor real (inercia) las ráfagas
                     cortas casi no mueven el carro ni dejan que la dirección llegue al tope. 0 = nunca
      rev_fuerte     pasos mínimos de esa reversa decidida
      girar_fuerte   pasos mínimos de ese avance decidido al tope
      lado_visto     qué hacer si al retroceder reaparece la cinta claramente de un lado:
                     0 = mantener el lado de la maniobra; 1 = creerle a la cinta si el lado venía de
                     un cambio de lado a ciegas (voltear), hasta que lo confirme; 2 = creerle siempre
      (Probados y descartados en el simulador, 29/11/2026: sostener el giro al tope cuando la cinta se
      va por el borde y saltarse la búsqueda adelante en curvas largas. Los dos empeoran: 89 % -> 81-86 %
      de pistas completadas. El avance al tope de la búsqueda es la mitad útil de la maniobra de 3 puntos.)
    Con crear(...) los parámetros terminados en _cm se dan en centímetros y se pasan a pasos
    con V, V_REVERSA y DT de config_carro.py (ver a_pasos).
    """

    def __init__(self, u_e=0.1, kd=0.0, umbral=0.5, pasos_agudo=0, pasos_tope=0, busqueda=0,
                 hueco=0, seguir_min=6, extra_reversa=0, extra_prop=0.0, margen_reversa=0,
                 max_reversa=60, salir_otro=1, max_girar=60, voltear=0, min_reversa=0, min_girar=0,
                 razon_ciego=1.0, salir_girar=0, prep=0, prep_max=99, escalar=0, rev_fuerte=0,
                 girar_fuerte=0, lado_visto=0, atras_recto=0, nombre="predictivo"):
        self.u_e, self.kd, self.umbral = u_e, kd, umbral
        self.pasos_agudo, self.pasos_tope, self.busqueda = pasos_agudo, pasos_tope, busqueda
        self.hueco, self.seguir_min = hueco, seguir_min
        self.extra_reversa, self.extra_prop = extra_reversa, extra_prop
        self.margen_reversa, self.max_reversa = margen_reversa, max_reversa
        self.salir_otro, self.max_girar = salir_otro, max_girar
        self.voltear = voltear
        self.min_reversa, self.min_girar, self.razon_ciego = min_reversa, min_girar, razon_ciego
        self.salir_girar = salir_girar
        self.prep, self.prep_max = prep, prep_max
        self.escalar, self.rev_fuerte, self.girar_fuerte = escalar, rev_fuerte, girar_fuerte
        self.lado_visto = lado_visto
        self.atras_recto = atras_recto   # pasos de reversa con las ruedas rectas al final de cada reversa
        self.nombre = nombre
        self.reiniciar()

    # ------------------------------------------------------------------
    def reiniciar(self):
        self.t = 0                    # pasos que ha manejado este conductor
        self.modo = SEGUIR
        self.n_modo = 0               # pasos en el modo actual
        self.lado = 1                 # último lado donde se vio la cinta (1 izq, -1 der)
        self.t_centrado = 0           # último paso con los dos sensores sobre la cinta
        self.n_seguir = 0             # pasos seguidos siguiendo la línea (modo seguir, visible)
        self.n_tope = 0               # pasos seguidos girando al tope hacia `lado` con la línea de ese lado
        self.n_ciego = 0              # pasos adelante desde la última vez que vio la cinta
        self.e_prev = 0.0
        self.e_hist = deque(maxlen=3)  # últimos errores con la línea visible
        self.rev_hasta_ver = None     # pasos de reversa que necesitó para volver a verla
        self.limite_rev = self.max_reversa
        self.n_otro = 0
        self.volteado = False         # ya cambió de lado en esta maniobra
        self.dudoso = False           # el lado salió de un cambio a ciegas y no se ha confirmado
        self.ultima = None            # última acción que eligió este conductor
        self.e_visto = None           # último error que vio este conductor
        self.lado_forzado = None      # lado que pidió el envoltorio de bifurcación (forzar_lado)
        self.n_ciclos = 0             # ciclos reversa -> adelante seguidos sin volver a seguir la línea
        self.min_rev_act = self.min_reversa
        self.min_gir_act = self.min_girar
        # diagnóstico (no se usa para decidir)
        self.cuenta = {BUSCAR: 0, REVERSA: 0, HUECO: 0}
        self.estimaciones = []        # (paso, pasos desde centrado, pasos al tope, decisión)

    def forzar_lado(self, lado):
        """El envoltorio de bifurcación sabe hacia qué lado está la rama pedida: usarlo como
        lado recordado en la próxima maniobra."""
        self.lado_forzado = lado; self.lado = lado

    def _cambiar(self, modo):
        self.modo = modo; self.n_modo = 0; self.n_seguir = 0
        decidida = bool(self.escalar) and self.n_ciclos >= self.escalar
        if modo == REVERSA:
            self.min_rev_act = max(self.min_reversa, self.rev_fuerte) if decidida else self.min_reversa
        if modo == GIRAR:
            self.min_gir_act = max(self.min_girar, self.girar_fuerte) if decidida else self.min_girar
        if modo == REVERSA:
            self.rev_hasta_ver = None; self.n_prep = 0; self.n_recto = 0
            self.n_ciego_inicio = self.n_ciego
            self.limite_rev = self.max_reversa
            if self.margen_reversa:
                self.limite_rev = min(self.max_reversa,
                                      round(self.n_ciego * self.razon_ciego) + self.margen_reversa)
        if modo == GIRAR:
            self.n_otro = 0
        if modo in self.cuenta:
            self.cuenta[modo] += 1

    # ------------------------------------------------------------------
    def _observar(self, perc, e):
        """Actualiza la memoria con la lectura de este paso (línea visible)."""
        if perc.l >= self.umbral and perc.r >= self.umbral:
            self.t_centrado = self.t
        if abs(e) > self.u_e:
            self.lado = 1 if e > 0 else -1
            self.dudoso = False
        self.e_hist.append(e)

    def _decidir_perdida(self):
        """Se acaba de perder la línea: estimar qué tan cerrada es la vuelta y elegir maniobra."""
        desde_centrado = self.t - self.t_centrado
        simultanea = len(self.e_hist) > 0 and max(abs(e) for e in self.e_hist) < 0.3
        if self.hueco and simultanea and desde_centrado <= 2 and self.n_seguir >= self.seguir_min:
            decision = HUECO
        elif ((self.pasos_agudo and desde_centrado <= self.pasos_agudo)
              or (self.pasos_tope and self.n_tope >= self.pasos_tope)
              or not self.busqueda):
            decision = REVERSA
        else:
            decision = BUSCAR
        self.estimaciones.append((self.t, desde_centrado, self.n_tope, decision))
        self._cambiar(decision)

    # ------------------------------------------------------------------
    def __call__(self, perc):
        # ¿Otro (el envoltorio de bifurcación) manejó los últimos pasos? Se nota porque la
        # acción anterior no es la que eligió este conductor o porque el error anterior que
        # guarda Percepcion no es el que vio este conductor. Entonces vuelve a seguir y toma
        # el lado de Percepcion (que sí vio todas las lecturas).
        if self.ultima is not None and (perc.last_a != self.ultima or perc.e_prev != self.e_visto):
            self._cambiar(SEGUIR); self.n_tope = 0; self.n_ciego = 0
            self.lado = perc.side if self.lado_forzado is None else self.lado_forzado
            self.t_centrado = self.t; self.e_hist.clear(); self.dudoso = False
        self.lado_forzado = None
        self.e_visto = perc.e
        a = self._elegir(perc)
        if perc.is_lost and ACTIONS[a][0] > 0:
            self.n_ciego += 1
        elif not perc.is_lost:
            self.n_ciego = 0; self.volteado = False
        self.ultima = a
        self.t += 1; self.n_modo += 1
        return a

    def _elegir(self, perc):
        perdida = perc.is_lost
        ve_l, ve_r = perc.l >= self.umbral, perc.r >= self.umbral
        ve_lado = ve_l if self.lado > 0 else ve_r
        ve_otro = ve_r if self.lado > 0 else ve_l

        # ---------- maniobras con la línea perdida (o recién encontrada) ----------
        if self.modo == HUECO:
            if not perdida:
                self.modo = SEGUIR
            elif self.n_modo >= self.hueco:
                self._cambiar(REVERSA)       # no era hueco: tratarla como esquina cerrada
            else:
                return ADELANTE[0]

        if self.modo == BUSCAR:
            if not perdida:
                self.modo = SEGUIR          # la encontró girando: seguirla normal
            elif self.n_modo >= self.busqueda:
                self._cambiar(REVERSA)
            else:
                return ADELANTE[self.lado]

        if self.modo == REVERSA:
            if not perdida and self.rev_hasta_ver is None:
                self.rev_hasta_ver = self.n_modo
                e = perc.e
                if (self.lado_visto == 2 or (self.lado_visto == 1 and self.dudoso)) and abs(e) > self.u_e:
                    self.lado = 1 if e > 0 else -1; self.dudoso = False
            if self.rev_hasta_ver is not None:
                extra = self.extra_reversa + round(self.extra_prop * self.rev_hasta_ver)
                if self.n_modo - self.rev_hasta_ver >= extra and self.n_modo >= self.min_rev_act:
                    if self.n_recto < self.atras_recto:
                        # como al manejar: enderezar y seguir un poco atrás para ganar espacio
                        self.n_recto += 1
                        return ATRAS[0]
                    if self.n_prep < self.prep and self.rev_hasta_ver <= self.prep_max:
                        # preparar la dirección para el avance
                        self.n_prep += 1
                        return ATRAS[self.lado]
                    self._cambiar(GIRAR)
                    return ADELANTE[self.lado]
            elif (self.voltear and not self.volteado
                  and self.n_modo >= round(self.n_ciego_inicio * self.razon_ciego) + self.voltear):
                self.lado = -self.lado; self.volteado = True; self.dudoso = True
            elif self.n_modo >= self.limite_rev:
                self._cambiar(GIRAR)
                return ADELANTE[self.lado]
            return ATRAS[-self.lado]        # la nariz gira hacia `lado`

        if self.modo == GIRAR:
            self.n_otro = self.n_otro + 1 if (ve_otro and not ve_lado) else 0
            if perdida:
                if self.n_modo >= self.max_girar:
                    self.modo = SEGUIR
                elif self.n_modo < self.min_gir_act:
                    return ADELANTE[self.lado]  # carrera mínima: seguir girando
                else:
                    self.n_ciclos += 1          # otra ida y vuelta sin agarrar la línea
                    self._cambiar(REVERSA)
                    return ATRAS[-self.lado]
            elif ((ve_l and ve_r) or (self.salir_otro and self.n_otro >= self.salir_otro)
                  or self.n_modo >= self.max_girar
                  or (self.salir_girar == 1 and ve_lado) or (self.salir_girar == 2 and (ve_l or ve_r))):
                self.modo = SEGUIR          # centrada o ya la cruzó: seguirla normal
            else:
                return ADELANTE[self.lado]  # sostener el giro aunque un sensor vea cinta

        # ---------- seguir la línea ----------
        if perdida:
            self._decidir_perdida()
            return self._elegir(perc)
        e = perc.e
        self._observar(perc, e)
        self.n_seguir += 1
        if self.n_seguir >= 3:
            self.n_ciclos = 0               # ya la está siguiendo: la maniobra funcionó
        de = e - self.e_prev
        self.e_prev = e
        ep = e + self.kd * de
        giro = _signo(ep) if abs(ep) > self.u_e else 0
        if giro != 0 and giro == self.lado and _signo(e) == self.lado:
            self.n_tope += 1
        else:
            self.n_tope = 0
        return ADELANTE[giro]


# ----------------------------------------------------------------------
#  Variantes para comparar (probar_predictivo.py las evalúa)
# ----------------------------------------------------------------------
VARIANTES = {
    # Las distancias van en cm (sufijo _cm) y se pasan a pasos con V y V_REVERSA de config_carro.py.
    # Con V = 0,2 m/s (1 paso = 1 cm) son los mismos valores que se ajustaron en pasos.
    # solo memoria del lado + giro sostenido: al perderla retrocede de una vez con la nariz
    # hacia el lado recordado, y adelante sostiene el giro hasta verla centrada
    "memoria": dict(),
    # + detecta huecos y cambia de lado si al deshacer el camino no reaparece la cinta
    "memoria+": dict(hueco_cm=4, voltear_cm=6),
    # + estima qué tan cerrada es la vuelta: si fue suave busca adelante al tope (6 cm);
    #   si se perdió a <= 3 cm de ir centrado o ya iba al tope >= 4 cm, reversa directa
    #   + al final de una reversa corta (<= 2,2 cm), 1 paso retrocediendo con las ruedas ya hacia el
    #   lado del avance (el motor de dirección tarda; ver `prep`). Con las medidas reales (14,3°,
    #   0,38 m/s) reduce a la mitad los pasos en la pista tipo foto, y a 0,38 m/s también ayuda con
    #   ruedas de 22° a 30°. OJO: a 0,2 m/s (con 30°) EMPEORA las esquinas cerradas (esquinas
    #   83 % -> 57 %, U 78 % -> 18 %): si se baja mucho la velocidad, usar "sin preparar"
    #   + (carro real, 29/11/2026) cambia de lado a los 12 cm y, tras 2 idas y vueltas sin agarrar la
    #   línea, hace una MANIOBRA DECIDIDA: 5 pasos de reversa y 8 de avance al tope sin interrumpirse.
    #   Con inercia del motor (TAU_MOTOR 0,1-0,3 s) sube de 0-15 % a 80-98 % en curvas.
    "predictivo": dict(u_e=0.23, umbral=0.458, kd=0.31, busqueda=5, pasos_agudo=1, pasos_tope=5, hueco=1, voltear=20, prep=1, prep_max=5, escalar=3, rev_fuerte=6, girar_fuerte=4, max_reversa=38, salir_otro=3, max_girar=36, min_reversa=2, min_girar=1, extra_reversa=1, salir_girar=1, lado_visto=1),   # optimizado con optimizar_conductor.py (en pasos)
    # el predictivo sin preparar la dirección (la versión de la primera ronda, en cm); mejor a 0,2 m/s
    "sin preparar": dict(busqueda_cm=6, pasos_agudo_cm=3, pasos_tope_cm=4, hueco_cm=4, voltear_cm=6),
    # el predictivo sin cambiar de lado (para ver qué aporta esa salvaguarda)
    "sin voltear": dict(busqueda_cm=6, pasos_agudo_cm=3, pasos_tope_cm=4, hueco_cm=4),
    # lo mismo, soltando el giro antes cuando el error ya viene bajando (menos zigzag)
    "predictivo suave": dict(busqueda_cm=6, pasos_agudo_cm=3, pasos_tope_cm=4, hueco_cm=4, voltear_cm=6,
                             kd=0.5),
}


ADELANTE_CM = ("busqueda", "hueco", "pasos_agudo", "pasos_tope", "min_girar", "max_girar", "seguir_min")
ATRAS_CM = ("voltear", "extra_reversa", "min_reversa", "max_reversa", "margen_reversa", "prep_max")


def a_pasos(params, v=None, v_reversa=None, dt=None):
    """Convierte los parámetros 'xxx_cm' a pasos con las velocidades de config_carro.py.
    Así el mismo conductor sirve si cambia la velocidad (1 paso = V * DT)."""
    import config_carro as C
    v = C.V if v is None else v
    v_reversa = C.V_REVERSA if v_reversa is None else v_reversa
    dt = C.DT if dt is None else dt
    cm_ad, cm_at = 100 * v * dt, 100 * v_reversa * dt
    salida = {}
    for k, x in params.items():
        if k.endswith("_cm"):
            base = k[:-3]
            paso = cm_ad if base in ADELANTE_CM else cm_at
            assert base in ADELANTE_CM + ATRAS_CM, k
            salida[base] = 0 if x == 0 else max(1, round(x / paso))
        else:
            salida[k] = x
    salida.setdefault("razon_ciego", cm_ad / cm_at)
    return salida


def crear(nombre="predictivo", **cambios):
    """Crea una variante por nombre; `cambios` sobreescribe parámetros (en pasos o en _cm)."""
    p = dict(VARIANTES[nombre]); p.update(cambios)
    return ConductorPredictivo(nombre=nombre, **a_pasos(p))
