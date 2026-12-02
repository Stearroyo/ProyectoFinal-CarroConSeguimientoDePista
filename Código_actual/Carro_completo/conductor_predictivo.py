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
                 girar_fuerte=0, lado_visto=0, atras_recto=0, otro_e=0.0, lado_e=None, girar_visto=0, lado_cruce=0.0,
                 pulso_e=0.0, pulso_n=2, contra_de=0.0, inercia=0, inercia_ad=0, ver_min=0.0, pico_min=0.0, escalar_crece=0, lado_ultimo=0.0,
                 ciclo_seguir=3, deshacer=0, deriv_reset=0,
                 nombre="predictivo"):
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
        # (carro real 30/11/2026) en el giro sostenido, contar también como "la cinta está del otro lado"
        # cuando el error apunta al otro lado con |e| > otro_e, aunque ningún sensor pase de `umbral`.
        # Sin esto, si la reversa reencuentra la cinta del lado contrario al recordado, sigue girando
        # hacia el lado viejo, se sale y retrocede hacia el lado equivocado (~30 cm en la pista).
        self.otro_e = otro_e
        # (carro real 30/11/2026) lado_e: |e| mínimo para recordar el lado de la cinta (antes, u_e). Con u_e
        # = 0,23, si lo último que vio fue la cinta en un sensor con |e| < 0,23 (la cruzó al zigzaguear),
        # seguía recordando el lado anterior y buscaba/retrocedía hacia el lado equivocado.
        self.lado_e = u_e if lado_e is None else lado_e
        # girar_visto: pasos mínimos adelante después de una reversa que SÍ volvió a ver la cinta. El motor
        # tarda en pasar de reversa a adelante: con 1 paso no alcanzaba a regresar a la cinta (la reversa la
        # cruzó), declaraba "perdida" otra vez y empezaba otra reversa larga alejándose de la cinta.
        self.girar_visto = girar_visto
        # lado_cruce: si la cinta pasó de un sensor al otro (el error anterior era > u_e de un lado y el de
        # ahora es > lado_cruce del otro), recordar el lado nuevo aunque el error sea chico.
        self.lado_cruce = lado_cruce
        # (pista real 30/11/2026: hacía más reversa en las rectas que en las curvas) el volante es todo o nada
        # y tarda en ir y volver; con los sensores 30 cm adelante, al corregir de golpe los sensores se pasan
        # de la cinta y la pierden. pulso_e: si |error| < pulso_e, gira solo 1 de cada `pulso_n` pasos (las
        # ruedas no llegan al tope: corrección más suave). contra_de: si el error ya viene bajando más rápido
        # que esto, enderezar un paso hacia el otro lado para frenar el giro del carro.
        self.pulso_e, self.pulso_n, self.contra_de = pulso_e, max(1, int(pulso_n)), contra_de
        # inercia / inercia_ad: al pasar de adelante a reversa (o al revés) el carro sigue rodando unos pasos
        # en el sentido anterior. Si las ruedas cambian de lado de inmediato, en esos pasos el carro gira AL
        # REVÉS y se tuerce más (se vio en el simulador con la física de la pista real). Durante los primeros
        # `inercia` pasos de cada reversa (e `inercia_ad` de cada avance de la maniobra) las ruedas se quedan
        # como estaban, así el carro sigue girando hacia el lado de la cinta mientras frena.
        self.inercia, self.inercia_ad = inercia, inercia_ad
        # ver_min: la reversa da la cinta por encontrada solo cuando un sensor la ve al menos así de fuerte
        # (carro real 30/11/2026: la reversa apenas rozaba el borde, 0,1-0,3, avanzaba 4 pasos que la inercia se
        # comía y volvía a perderla: ~100 idas y vueltas en el mismo lugar). 0 = basta con no estar perdida.
        self.ver_min = ver_min
        # pico_min: (16:33) con ver_min = 0,4, si la reversa pasaba por la cinta con lecturas de 0,33-0,39 no la daba
        # por encontrada y retrocedía hasta max_reversa (~50 cm). Ahora también termina en el PUNTO MÁS CERCANO a
        # la cinta: si la lectura llegó a >= pico_min y ya bajó al 70 % de su máximo, el sensor pasó sobre ella.
        self.pico_min = pico_min
        # escalar_crece: (pedido 30/11: "avanza y reversa pero vuelve al mismo lugar") cada ida y vuelta fallida
        # DESPUÉS de empezar la maniobra decidida suma estos pasos a su reversa y a su avance mínimos, así no
        # repite el mismo movimiento y cae siempre en el mismo lugar.
        self.escalar_crece = escalar_crece
        # lado_ultimo: (datos reales del 30/11: en 1944 pérdidas el carro buscó del lado correcto el 80 %; buscar
        # hacia el lado de la ÚLTIMA lectura con la cinta visible acierta el 91 %) al perder la cinta, el lado
        # recordado pasa a ser el de la última lectura visible si |error| > lado_ultimo (0 = apagado)
        self.lado_ultimo = lado_ultimo
        # ciclo_seguir: (carro real 01/12, corridas 10:16 y 10:43: 20 s de ida y vuelta en una curva cerrada) la
        # maniobra solo cuenta como buena si después SIGUE la cinta estos pasos; antes bastaban 3 y una pérdida
        # en modo seguir no se contaba como intento fallido, así la maniobra decidida (escalar) nunca llegaba.
        self.ciclo_seguir = ciclo_seguir
        # deshacer = 1 (pedido 01/12: "que guarde los últimos datos de negro y se devuelva por ese mismo lugar"): la
        # reversa REPITE AL REVÉS los pasos dados desde la última lectura con cinta (mismo giro, sentido contrario;
        # cada paso adelante se deshace con razon_ciego pasos atrás) y después sigue con la reversa normal.
        self.deshacer = deshacer
        # deriv_reset = 1 (01/12/2026 ~20:30, desktop; corrida #23, V1 pidiendo la derecha: FALLÓ): cuando otro (la maniobra
        # de la V o el verde) manejó los últimos pasos, al retomar el control el conductor comparaba contra el error de ANTES
        # de la maniobra (5 s atrás). Con la cinta centrada (e = -0,03) y el error viejo -0,27, la "variación" 0,24 disparaba
        # `contra_de` y giraba a la IZQUIERDA (adelante-izq), perdía la cinta y se iba por la otra rama. Con 1, al retomar
        # se toma el error actual como el anterior (variación 0). 0 = como antes. Solo cambia el primer paso tras otro.
        self.deriv_reset = deriv_reset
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
        self.n_pulso = 0
        self.e_hist = deque(maxlen=3)  # últimos errores con la línea visible
        self.rev_hasta_ver = None     # pasos de reversa que necesitó para volver a verla
        self.pico = 0.0; self.pico_e = 0.0   # lectura más alta en esta reversa y el error en ese momento
        self.e_ult_visible = 0.0      # error de la última lectura con la cinta visible
        self.t_forzado = -10 ** 6     # cuándo la bifurcación fijó el lado (no se cambia por 20 pasos)
        self.limite_rev = self.max_reversa
        self.n_otro = 0
        self.volteado = False         # ya cambió de lado en esta maniobra
        self.dudoso = False           # el lado salió de un cambio a ciegas y no se ha confirmado
        self.ultima = None            # última acción que eligió este conductor
        self.camino = []              # pasos desde la última lectura con cinta (para deshacer)
        self.plan_rev = []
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
        self.lado_forzado = lado; self.lado = lado; self.t_forzado = self.t

    def _cambiar(self, modo):
        self.modo = modo; self.n_modo = 0; self.n_seguir = 0
        decidida = bool(self.escalar) and self.n_ciclos >= self.escalar
        crece = self.escalar_crece * max(0, self.n_ciclos - self.escalar) if decidida else 0
        if modo == REVERSA:
            self.min_rev_act = max(self.min_reversa, self.rev_fuerte + crece) if decidida else self.min_reversa
        if modo == GIRAR:
            self.min_gir_act = max(self.min_girar, self.girar_fuerte + crece) if decidida else self.min_girar
            if self.girar_visto and self.rev_hasta_ver is not None:
                self.min_gir_act = max(self.min_gir_act, self.girar_visto)
        if modo == REVERSA:
            self.rev_hasta_ver = None; self.n_prep = 0; self.n_recto = 0; self.pico = 0.0; self.pico_e = 0.0
            self.n_ciego_inicio = self.n_ciego
            self.plan_rev = []
            if self.deshacer:
                acum = 0.0
                for d, g in reversed(self.camino):
                    if d > 0:
                        acum += self.razon_ciego
                        while acum >= 1.0:
                            self.plan_rev.append(g); acum -= 1.0
            self.limite_rev = self.max_reversa
            if self.margen_reversa:
                self.limite_rev = min(self.max_reversa,
                                      round(self.n_ciego * self.razon_ciego) + self.margen_reversa)
        if modo == GIRAR:
            self.n_otro = 0
        if modo in self.cuenta:
            self.cuenta[modo] += 1

    def _atras(self):
        return ATRAS[self.lado if self.n_modo < self.inercia else -self.lado]

    def _girar(self):
        return ADELANTE[-self.lado if self.n_modo < self.inercia_ad else self.lado]

    # ------------------------------------------------------------------
    def _observar(self, perc, e):
        """Actualiza la memoria con la lectura de este paso (línea visible)."""
        if perc.l >= self.umbral and perc.r >= self.umbral:
            self.t_centrado = self.t
        if abs(e) > self.lado_e:
            self.lado = 1 if e > 0 else -1
            self.dudoso = False
        elif (self.lado_cruce and abs(e) > self.lado_cruce and self.e_hist
              and abs(self.e_hist[-1]) > self.u_e and _signo(self.e_hist[-1]) == -_signo(e)):
            self.lado = _signo(e)            # la cruzó: ahora está del otro lado
            self.dudoso = False
        self.e_hist.append(e)

    def _usar_lado_ultimo(self):
        if (self.lado_ultimo and abs(self.e_ult_visible) > self.lado_ultimo
                and self.t - self.t_forzado > 20):        # tras la bifurcación manda el lado de la rama
            self.lado = 1 if self.e_ult_visible > 0 else -1

    def _decidir_perdida(self):
        """Se acaba de perder la línea: estimar qué tan cerrada es la vuelta y elegir maniobra."""
        self._usar_lado_ultimo()
        if self.ciclo_seguir > 3 and self.n_seguir < self.ciclo_seguir:
            self.n_ciclos += 1                  # la siguió muy poco desde la maniobra anterior: otro intento fallido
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
            if self.deriv_reset:
                self.e_prev = perc.e                # no comparar contra el error de antes de la maniobra
        if not perc.is_lost:
            self.e_ult_visible = perc.e
        self.lado_forzado = None
        self.e_visto = perc.e
        a = self._elegir(perc)
        if perc.is_lost and ACTIONS[a][0] > 0:
            self.n_ciego += 1
        elif not perc.is_lost:
            self.n_ciego = 0; self.volteado = False
        self.ultima = a
        if not perc.is_lost:
            self.camino = []
        elif ACTIONS[a][0] != 0:
            self.camino.append(ACTIONS[a])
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
            m = max(perc.l, perc.r)
            paso_pico = self.pico_min and self.pico >= self.pico_min and m < 0.7 * self.pico
            if m > self.pico:
                self.pico, self.pico_e = m, perc.e   # dónde estaba la cinta en el punto más cercano
            if self.rev_hasta_ver is None and ((not perdida and m >= self.ver_min) or paso_pico):
                self.rev_hasta_ver = self.n_modo
                e = self.pico_e if paso_pico else perc.e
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
                    return self._girar()
            # (30/11/2026) solo con la cinta PERDIDA: si la ve débil (por debajo de ver_min), `volteado` se borra en
            # cada paso (ver __call__) y el lado cambiaba en CADA paso: la dirección golpeaba izq-der-izq... y el carro
            # se quedaba pegado en reversa (corrida 17:32, 9 veces)
            elif (perdida and self.voltear and not self.volteado
                  and self.n_modo >= round(self.n_ciego_inicio * self.razon_ciego) + self.voltear):
                self.lado = -self.lado; self.volteado = True; self.dudoso = True
            elif self.n_modo >= self.limite_rev:
                self._cambiar(GIRAR)
                return self._girar()
            if self.plan_rev:
                return ATRAS[self.plan_rev.pop(0)]   # deshaciendo el camino hasta el último negro
            return self._atras()            # la nariz gira hacia `lado`

        if self.modo == GIRAR:
            otro = (ve_otro and not ve_lado) or (
                self.otro_e and not perdida and _signo(perc.e) == -self.lado and abs(perc.e) > self.otro_e)
            self.n_otro = self.n_otro + 1 if otro else 0
            if perdida:
                if self.n_modo >= self.max_girar:
                    self.modo = SEGUIR
                elif self.n_modo < self.min_gir_act:
                    return self._girar()        # carrera mínima: seguir girando
                else:
                    self.n_ciclos += 1          # otra ida y vuelta sin agarrar la línea
                    self._usar_lado_ultimo()
                    self._cambiar(REVERSA)
                    return self._atras()
            elif ((ve_l and ve_r) or (self.salir_otro and self.n_otro >= self.salir_otro)
                  or self.n_modo >= self.max_girar
                  or (self.salir_girar == 1 and ve_lado) or (self.salir_girar == 2 and (ve_l or ve_r))):
                self.modo = SEGUIR          # centrada o ya la cruzó: seguirla normal
            else:
                return self._girar()        # sostener el giro aunque un sensor vea cinta

        # ---------- seguir la línea ----------
        if perdida:
            self._decidir_perdida()
            return self._elegir(perc)
        e = perc.e
        self._observar(perc, e)
        self.n_seguir += 1
        if self.n_seguir >= max(3, self.ciclo_seguir):
            self.n_ciclos = 0               # ya la está siguiendo: la maniobra funcionó
        de = e - self.e_prev
        self.e_prev = e
        ep = e + self.kd * de
        giro = _signo(ep) if abs(ep) > self.u_e else 0
        if giro != 0 and self.pulso_e and abs(ep) < self.pulso_e:
            if self.n_pulso % self.pulso_n:
                giro = 0                    # pulso: este paso con las ruedas rectas
            self.n_pulso += 1
        else:
            self.n_pulso = 0
        if (giro == 0 and self.contra_de and abs(de) > self.contra_de and _signo(de) == -_signo(e)
                and abs(e) < self.u_e):
            giro = _signo(de)               # frenar el giro del carro antes de pasarse de la cinta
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
    #   (30/11/2026) pasos_tope 5 -> 0: en el carro real "llevaba 5 pasos girando al tope" pasaba en plena recta
    #   y lo mandaba directo a reversa; en el simulador sin esa regla completa igual o un poco más (foto 99->100 %).
    #   (30/11/2026, tarde) RE-ENTRENADO en una copia de la pista real (optimizar_pista_real.py: octágono en
    #   sentido horario, 8 esquinas de 45° a la derecha, V en el lado izquierdo, giro a la derecha débil e
    #   inercia del motor), 2 rondas de ~1200 candidatos. Elegido el que funciona en la pista real Y en las
    #   genéricas: en 200 vueltas de la pista real completa igual que el anterior (84 %) pero 34 % más rápido
    #   (773 pasos vs 1172) y con menos reversa (40 % vs 49 %); en las genéricas completa 87 % (antes 79 %).
    #   Usa `inercia` = 4 (las ruedas esperan a que el carro deje de rodar hacia adelante al empezar la reversa)
    #   y busca 7 pasos adelante antes de retroceder (en pi_conducir: BUSQUEDA_PI).
    #   (30/11/2026, ronda 3: avance y reversa a PWM 130, "Sostén a la derecha" 70) "REGRESAR AL ÚLTIMO NEGRO Y
    #   AVANZAR" (pedido): la reversa dura solo hasta volver a ver la cinta (prep, rev_fuerte, min_reversa y
    #   extra_reversa en 0). En 300 vueltas de la pista real completa igual (87 %) que con esos pasos extra, 5 %
    #   más lento, y es el único que nunca da media vuelta en las pistas genéricas (0/240 vs 8/240).
    #   (16:15) en la pista daba ~100 idas y vueltas en el mismo lugar: la reversa apenas rozaba el borde y la
    #   maniobra decidida avanzaba solo 4 pasos. Ahora la reversa termina con un sensor >= 0,4 sobre la cinta
    #   (ver_min) y la maniobra decidida retrocede >= 6 y avanza >= 8 pasos: simulador 82 -> 86 %, 7 % más rápido.
    #   (16:33) con 0,4 la reversa pasaba la cinta leyendo 0,33-0,39 y retrocedía ~50 cm: ahora ver_min 0,3 y
    #   termina también en el punto más cercano (pico_min 0,15). Simulador 88-98 %, sin medias vueltas.
    #   (30/11/2026 ~18:00, ronda 4: 2400 variantes, castigo a reversas de >30 pasos y a "atascos" = 3 s sin
    #   avanzar 5 cm; validado con el arreglo de `voltear` y sin `inercia`, como corre en la Pi con ESPERA_GIRO):
    #   en 400 vueltas de la pista real completa igual (88 %), reversas largas 1,14 -> 0,33 por vuelta (-71 %) y
    #   atascos 1,06 -> 0,98. Reversa máxima 16 pasos y cambio de lado a los 8 pasos sin ver la cinta.
    #   (01/12/2026, entrenamiento de la noche en sim_realista.py: el loop de la Pi con pausa de giro, fricción,
    #   patinaje, relieves, reflejos, pegues y vibración calibrados con las corridas reales; 6000 variantes, 8,5 h)
    #   validado en 1500 vueltas nuevas: completa 90 -> 96 %, atascos 2,33 -> 1,58 por vuelta, cruces bruscos 7,0 -> 5,8;
    #   en la versión "dura" (más golpes, reflejos y vibración) 85 -> 95 %. Va con ESPERA_GIRO = 2 y BUSQUEDA_PI = 5.
    #   (01/12/2026 ~10:10, pedido del usuario: "tiene que haber un límite en esa reversa") max_reversa 17 -> 15.
    #   Simulador con el freno calibrado a las reversas reales: reversas de 16+ pasos 18 % -> 4 %, completa 95 -> 93,5 %.
    #   Topes más cortos (12) o "volver solo lo avanzado" no bajan lo retrocedido por vuelta y se pierde mucho más.
    #   (01/12/2026 ~12:30, DESKTOP, entrenamiento D2 en la GPU con la V real: aviso 0,20-0,32 m, para al ver el amarillo,
    #   V v3 con comprometido=1, inercia=0, tope de reversa 15, castigo a cruces bruscos y a reversas de 16+ pasos, premio
    #   por acertar la rama). validar_candidato.py (procesador, V real a 0,26 m): completa 97,8 -> 99,4 %, atascos
    #   1,34 -> 1,06, reversas 16+ 2,4 -> 1,7 %, rama izq 97 -> 99 %, der 38 -> 45 %; con verde 97,2 -> 99,5 %; duro
    #   95,1 -> 97,9 %. Empeora: +1 % de pasos (1092 -> 1103). Ver INFORME_DESKTOP.md. Va con la V de
    #   bifurcacion_decidida.PARAMETROS (acercar_cm 31, busca 1, umbral 0,351). El anterior: "predictivo 01dic manana".
    # (01/12/2026 ~17:40, laptop) la usuaria pidió desactivar el J27 y probar sin él: vuelve el D2 como activo.
    # (~21:30) se probó con deriv_reset=1 (v17); la usuaria pidió volver a la v16 (~21:45): sin deriv_reset.
    "predictivo": dict(u_e=0.195, umbral=0.349, kd=0.769, busqueda=5, pasos_agudo=3, pasos_tope=6, hueco=1, voltear=9, prep=1, prep_max=2, escalar=5, rev_fuerte=1, girar_fuerte=8, max_reversa=15, salir_otro=4, max_girar=43, min_reversa=0, min_girar=1, extra_reversa=0, salir_girar=2, lado_visto=2, otro_e=0.279, girar_visto=7, lado_cruce=0.213, atras_recto=0, pulso_e=0.6, pulso_n=3, contra_de=0.146, inercia=0, inercia_ad=0, ver_min=0.225, pico_min=0.281, escalar_crece=2, lado_ultimo=0.241, ciclo_seguir=3),   # en pasos de 50 ms
    "predictivo D2": dict(u_e=0.195, umbral=0.349, kd=0.769, busqueda=5, pasos_agudo=3, pasos_tope=6, hueco=1, voltear=9, prep=1, prep_max=2, escalar=5, rev_fuerte=1, girar_fuerte=8, max_reversa=15, salir_otro=4, max_girar=43, min_reversa=0, min_girar=1, extra_reversa=0, salir_girar=2, lado_visto=2, otro_e=0.279, girar_visto=7, lado_cruce=0.213, atras_recto=0, pulso_e=0.6, pulso_n=3, contra_de=0.146, inercia=0, inercia_ad=0, ver_min=0.225, pico_min=0.281, escalar_crece=2, lado_ultimo=0.241, ciclo_seguir=3),   # en pasos de 50 ms
    # (01/12/2026 ~17:00, DESKTOP, entrenamiento J en el simulador RECALIBRADO con las corridas #10-#12; V v10 congelada)
    # candidato para PRUEBA A/B en la pista, NO activo: atascos -22 % (5,85 -> 4,55 por vuelta), completa 92,1 -> 94,3 %,
    # 3 % más rápido, rama izq/der 95/88 -> 97/89 %; empeora: cruces bruscos +7-10 %, reversas 16+ con verde 3,5 -> 3,7 %.
    # Ver INFORME_DESKTOP.md. Para probarlo: VARIANTES["predictivo"] = VARIANTES["predictivo J27"] (busqueda sigue en 5).
    "predictivo J27": dict(u_e=0.163, umbral=0.25, kd=0.769, busqueda=5, pasos_agudo=3, pasos_tope=5, hueco=1, voltear=14, prep=2, prep_max=3, escalar=5, rev_fuerte=0, girar_fuerte=8, max_reversa=15, salir_otro=4, max_girar=46, min_reversa=0, min_girar=1, extra_reversa=0, salir_girar=2, lado_visto=2, otro_e=0.33, girar_visto=8, lado_cruce=0.195, atras_recto=0, pulso_e=0.585, pulso_n=3, contra_de=0.133, inercia=0, inercia_ad=0, ver_min=0.286, pico_min=0.281, escalar_crece=1, lado_ultimo=0.227, ciclo_seguir=3),   # en pasos de 50 ms
    "predictivo 01dic manana": dict(u_e=0.204, umbral=0.361, kd=0.8, busqueda=5, pasos_agudo=2, pasos_tope=5, hueco=3, voltear=9, prep=2, prep_max=1, escalar=4, rev_fuerte=3, girar_fuerte=9, max_reversa=15, salir_otro=1, max_girar=44, min_reversa=2, min_girar=1, extra_reversa=0, salir_girar=1, lado_visto=0, otro_e=0.289, girar_visto=5, lado_cruce=0.207, atras_recto=0, inercia=0, inercia_ad=0, pulso_e=1.01, pulso_n=2, contra_de=0.137, ver_min=0.386, pico_min=0.247, escalar_crece=2, lado_ultimo=0.153),   # el de antes del D2 del desktop (en pasos de 50 ms)
    #   (22:05) lado_ultimo 0,15: en 1944 pérdidas reales acierta el lado 88 % (antes 80 %); simulador igual
    #   (22:10) ver_min 0,464 -> 0,3: con la calibración actual la reversa no daba la cinta por vista y llegaba a
    #   los 16 pasos en plena recta. Simulador igual o mejor. (Y en el ESP32 avance/reversa 120 -> 110: 93 -> 98 %)
    #   (22:12) en la recta zigzagueaba cada vez más (cinta de un sensor al otro cada 0,3 s, giro siempre al tope)
    #   hasta salirse: ahora al SEGUIR la cinta el giro es SIEMPRE en pulsos (1 de cada 2 pasos) y kd 0,43 -> 0,8
    #   (suelta antes cuando la cinta ya vuelve). Las maniobras con la cinta perdida siguen al tope. Simulador 98-99 %.
    # el de la ronda 4 + ajustes del 30/11 en la noche (antes del entrenamiento realista)
    "predictivo ronda4": dict(u_e=0.221, umbral=0.44, kd=0.8, busqueda=6, pasos_agudo=1, pasos_tope=4, hueco=3, voltear=8, prep=2, prep_max=1, escalar=4, rev_fuerte=2, girar_fuerte=7, max_reversa=16, salir_otro=3, max_girar=40, min_reversa=2, min_girar=2, extra_reversa=0, salir_girar=1, lado_visto=0, otro_e=0.289, girar_visto=6, lado_cruce=0.214, atras_recto=1, inercia=0, inercia_ad=0, pulso_e=1.01, pulso_n=2, contra_de=0.167, ver_min=0.3, pico_min=0.247, escalar_crece=2, lado_ultimo=0.15),   # en pasos de 50 ms
    # el de antes de la ronda 4
    "predictivo ronda3": dict(u_e=0.178, umbral=0.413, kd=0.242, busqueda=7, pasos_agudo=1, pasos_tope=0, hueco=1, voltear=23, prep=0, prep_max=6, escalar=2, rev_fuerte=6, girar_fuerte=8, max_reversa=39, salir_otro=3, max_girar=35, min_reversa=0, min_girar=2, extra_reversa=0, salir_girar=1, lado_visto=2, otro_e=0.048, girar_visto=2, lado_cruce=0.146, atras_recto=0, inercia=4, inercia_ad=0, ver_min=0.3, pico_min=0.15),   # en pasos de 50 ms
    # el de antes del re-entrenamiento (30/11/2026 mediodía), por si hay que volver
    "predictivo 30nov": dict(u_e=0.23, umbral=0.458, kd=0.31, busqueda=5, pasos_agudo=1, pasos_tope=0, hueco=1, voltear=20, prep=1, prep_max=5, escalar=3, rev_fuerte=6, girar_fuerte=4, max_reversa=38, salir_otro=2, max_girar=36, min_reversa=2, min_girar=1, extra_reversa=1, salir_girar=1, lado_visto=1, otro_e=0.10, girar_visto=3, lado_cruce=0.10),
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
