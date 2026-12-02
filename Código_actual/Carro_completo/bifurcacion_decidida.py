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
import config_carro as C

ADELANTE = {g: ACTIONS.index((1, g)) for g in (-1, 0, 1)}
ATRAS = {g: ACTIONS.index((-1, g)) for g in (-1, 0, 1)}

# entrenar_bifurcacion.py --fuerte (29/11/2026, ~150.000 bifurcaciones; ver pruebas_bifurcacion_fuerte_v2/RESUMEN.md).
# En 2000 pistas nuevas: rama pedida 87 % (izquierda 89 %, derecha 85 %) y completa 91 % de las pistas.
# Seguir el borde (la vieja): 52 % (54 % / 50 %). Se eligió el mejor equilibrio entre acertar y completar
# (otras aciertan 90-93 % pero completan solo 50-85 %).
PARAMETROS = dict(buscar_atras=34, reversa=14, giro_reversa=1, avance_min=0, avance=15, cortar=1, ventana=43,
                  busca=3, busca_atras=17, memoria=0, umbral=0.378, comprometido=1, atras_recto=0,
                  acercar_cm=0, volver=0, volver_extra=6, entrar=0, entrar_der=0, atras_extra=0, atras_extra_der=2, acercar_der=0,
                  buscar_atras_der=2, reversa_der=-1, avance_der=-1, atras_tronco=0, atras_tronco_der=-1, atras_tronco_dos=0,
                  reversa_max_cm=0, ventana_ad=0, busca_fin=0, borde_min=0, post_bloqueo=0,
                  rev_presupuesto=0, post_avance=0, post_forzar=0)
# post_forzar = 1 (pedido de la usuaria: "luego de hacer reversa sigue forzando derecha"): en los pasos de post_bloqueo,
#   avanzar recto también se cambia por avanzar girando hacia la rama pedida (no solo bloquear la otra). 0 = como antes.
# rev_presupuesto / post_avance (01/12/2026 ~20:40, desktop; pedido de la usuaria tras la corrida #23: "al tocar amarillo se
#   hizo muchísimo para atrás; hay que poner un límite de reversa al tocar amarillo para forzarlo a casi solo avanzar y
#   forzar la dirección marcada"). rev_presupuesto > 0: máximo de pasos de REVERSA en total desde el aviso; gastado, toda
#   reversa (de la maniobra o del conductor) se cambia por ADELANTE hacia la rama pedida. post_avance: pasos después de
#   terminar la maniobra en los que el límite sigue valiendo. 0 / 0 = como antes. (En la V1 de la #23 fueron ~34 pasos atrás.)
# busca_fin / borde_min / post_bloqueo (01/12/2026 ~20:00, desktop, TAREA corrida #23: la K terminaba justo después de 18
#   pasos atrás con la cinta perdida y el conductor normal elegía la rama 50/50). Por defecto 0 = como antes.
#   busca_fin: si la búsqueda del borde se agota (busca + busca_atras), seguir ADELANTE hacia la rama pedida estos pasos
#     antes de terminar. borde_min: la maniobra solo termina tras estos pasos siguiendo el borde CON la cinta vista.
#   post_bloqueo: estos pasos después de terminar, el conductor normal no puede avanzar girando hacia la OTRA rama.
# reversa_max_cm / ventana_ad (01/12/2026 ~18:15, desktop, TAREA v13 "forzar la curva"; corrida #19: la maniobra retrocedía
#   hasta volver a la recta y la ventana se gastaba en reversas): reversa_max_cm > 0 = tope de lo que la maniobra puede
#   retroceder (odometría neta desde el aviso); al llegar, deja las fases de reversa y pasa a `avance` (girar al tope hacia
#   la rama), y la búsqueda del borde ya no retrocede: sigue adelante hacia la rama. ventana_ad = 1: la `ventana` cuenta solo
#   los pasos ADELANTE. 0 / 0 = como antes.
# atras_tronco / atras_tronco_der / atras_tronco_dos (01/12/2026 ~16:20, desktop, TAREA_DESKTOP 16:10, corrida #10): si al
#   EMPEZAR la maniobra los sensores VEN la cinta (el carro llegó montado en un tramo inclinado, no en el hueco), retroceder
#   RECTO estos pasos para volver a la división antes de la `reversa` (+ atras_tronco_dos si los DOS sensores la ven).
#   atras_tronco_der: lo mismo cuando la rama pedida es la derecha (-1 = igual que atras_tronco). 0 = como antes.
# (01/12/2026 ~14:45, DESKTOP, v10: búsqueda grande de la V en la GPU con la V MEDIDA en el simulador, aviso 3-9 cm después
#   de la división y para; 32.000 maniobras x 100 vueltas; puntaje = la peor rama) sobre la v9: buscar_atras 33 -> 34,
#   ventana 42 -> 43, busca_atras 13 -> 17, atras_extra_der 0 -> 2, buscar_atras_der -1 -> 2 (en la DERECHA casi no
#   retrocede recto antes de la maniobra), memoria 1 -> 0 (sin efecto con comprometido = 1).
#   validar_candidato.py: derecha 92 -> 96 %, izquierda 98 -> 99 %, completa 98,9 -> 99,1 %; con verde derecha 91 -> 95 %,
#   completa 98,8 -> 98,4 %; duro derecha 86 -> 88 %. Ver INFORME_DESKTOP.md. La v9, por si hay que volver:
# (01/12/2026 ~18:40, DESKTOP, entrenamiento K "V forzada", TAREA v13) CANDIDATO para la pista, NO activo (decide la
#   laptop): entrenado con el carro llegando TORCIDO a la V (-10° a +25°, ±3 cm) como en la pista. Retrocede poco en la
#   derecha con tope por odometría (reversa_max_cm 20) y fuerza el giro sin cortar (cortar 0, avance_der 11). GPU: la
#   derecha llegando torcido 82 -> 91 % (a +25° 71 -> 92 %; a +25° y 2 cm a la izquierda 51 -> 80 %), izquierda 93 -> 96 %.
#   Para probarlo: PARAMETROS = dict(PARAMETROS_K). Ver INFORME_DESKTOP.md.
PARAMETROS_K = dict(PARAMETROS, buscar_atras=33, reversa=3, giro_reversa=1, avance_min=2, avance=16, cortar=0, ventana=43, busca=5, busca_atras=18, umbral=0.376, atras_extra=0, atras_extra_der=8, comprometido=1, memoria=1, buscar_atras_der=4, reversa_der=12, avance_der=11, atras_tronco=4, atras_tronco_der=11, atras_tronco_dos=1, reversa_max_cm=20, ventana_ad=0, acercar_cm=0, volver=0)
# (01/12/2026 ~21:10, DESKTOP) PRUEBA EN LA PISTA elegida por la usuaria ("la literal"): la K + bloqueo de reversa al tocar
#   amarillo (máx. 20 pasos de reversa en total desde el aviso; el límite sigue 20 pasos después de la maniobra) y seguir
#   forzando la dirección marcada 6 pasos después (post_bloqueo + post_forzar). NO activo. En el simulador sale MUCHO peor
#   (completa 89 -> 44 %, derecha torcida 86 -> 75 %), pero el simulador contradice a la pista en la reversa de la V.
#   Para probarlo: PARAMETROS = dict(PARAMETROS_K_FRENO) y en conductor_predictivo.VARIANTES["predictivo"] deriv_reset=1.
PARAMETROS_K_FRENO = dict(PARAMETROS_K, rev_presupuesto=20, post_avance=20, post_bloqueo=6, post_forzar=1)
PARAMETROS_V9 = dict(PARAMETROS, buscar_atras=33, ventana=42, busca_atras=13, memoria=1, atras_extra_der=0,
                     buscar_atras_der=-1)
# (01/12/2026 ~15:10, laptop, optimizar_v.py con la V MEDIDA: aviso 3-9 cm después de la división y para; 160 x 200
#   vueltas + 1000 nuevas) sobre la v2: reversa 11 -> 14, avance_min 1 -> 0, cortar 0 -> 1, umbral 0,36 -> 0,378:
#   derecha 71,5 -> 90,6 %, izquierda 98,7 -> 99,1 %, completa 98,9 -> 99,6 %.
# buscar_atras_der / reversa_der / avance_der (01/12/2026, desktop): si son >= 0, reemplazan a buscar_atras / reversa /
#   avance cuando la rama pedida es la DERECHA (el carro gira más débil a la derecha: con reversa y avance distintos por
#   lado se arma una vuelta de 3 puntos propia para la derecha). -1 = igual que la izquierda (como antes).
# (01/12/2026 ~14:40) V MEDIDA por la usuaria: el amarillo (7 cm de largo) termina 14 cm antes de la división y el
#   sensor de color va 24 cm detrás: al contarlo, los sensores de cinta ya están ~6-8 cm DENTRO de la V. La v3
#   (acercar 31 cm) daba derecha 3 % (en la pista: siempre a la izquierda). Vuelve la v2 original (acercar_cm = 0),
#   que es para "los sensores ya están en la V": derecha 70 %, izquierda 99 %. La v3 queda en PARAMETROS_V3.
PARAMETROS_V3 = dict(buscar_atras=33, reversa=11, giro_reversa=1, avance_min=1, avance=15, cortar=0, ventana=50,
                     busca=1, busca_atras=13, memoria=1, umbral=0.331, comprometido=1, atras_recto=0,
                     acercar_cm=31, volver=0, volver_extra=6, entrar=0, entrar_der=0, atras_extra=0, atras_extra_der=7,
                     acercar_der=0, buscar_atras_der=-1, reversa_der=-1, avance_der=-1)
# (01/12/2026 ~14:10, laptop, optimizar_v.py: 160 V x 200 vueltas + 1000 nuevas, aviso 20-32 cm y para) umbral 0,351 ->
#   0,331, ventana 42 -> 50, atras_extra_der 8 -> 7: derecha 56 -> 62 %, izquierda 99,6 %, completa 99,7 %.
#   Comprometerse antes en la derecha (acercar_der 8-20) EMPEORA (30-48 %): queda apagado.
# acercar_der: si > 0, distancia de acercamiento cuando la rama pedida es la DERECHA (se compromete antes o después).
# atras_extra / atras_extra_der (01/12/2026 ~13:30, pista real, corrida #4: pidiendo la DERECHA, la cinta se le escapaba
#   por la derecha una y otra vez: la rama dobla más cerrado de lo que el carro gira a la derecha. La búsqueda retrocedía
#   solo hasta volver a verla y avanzaba con el mismo ángulo): al reencontrar la cinta en esa reversa (nariz hacia la
#   rama), seguir retrocediendo estos pasos más para ganar ángulo, como al manejar en una curva cerrada.
# (01/12/2026 ~12:30, DESKTOP, D2: entrenado junto con conductor_predictivo.VARIANTES["predictivo"]; ver INFORME_DESKTOP.md)
# acercar_cm 30 -> 31, busca 3 -> 1, umbral 0,36 -> 0,351. La v3 de antes, por si hay que volver:
PARAMETROS_V3_30CM = dict(PARAMETROS, busca=3, umbral=0.36, acercar_cm=30)
# Versión 3 (01/12/2026, pista real). El amarillo se ve con los sensores de cinta ~26 cm ANTES de la V y en ese lado
# hay una esquina de 45° a la derecha justo antes de la división. La v2 suponía los sensores ya en la V: retrocedía
# (hasta 33 + 11 pasos), forzaba 15 pasos hacia la rama y, si se perdía, 13 pasos atrás a ciegas: regresaba por el
# tronco hasta el amarillo y terminaba siguiendo la recta de atrás (corrida 10:43).
#   acercar_cm > 0: después del aviso maneja el conductor NORMAL (pasa la esquina) hasta avanzar esa distancia
#      (odometría con los pasos adelante/atrás); ahí sigue el BORDE de la rama pedida (sin reversa inicial).
#   entrar: al terminar de acercarse, ADELANTE al tope hacia la rama pedida estos pasos (+ entrar_der si es la
#      derecha: el carro gira más débil a la derecha) y después sigue el borde.
#   volver = 1 (pedido: "que guarde los últimos datos de negro y se devuelva por ese mismo lugar"): si pierde la
#      cinta siguiendo el borde, DESHACE los pasos dados desde la última lectura con cinta (mismo giro, sentido
#      contrario, en orden inverso) y vuelve a ese punto; si no aparece, `volver_extra` pasos adelante hacia la rama
#      pedida. Ya no retrocede a ciegas.
M_ADELANTE = C.V * 0.88 * C.DT     # m por paso con PWM 110 (~0,88 de lo medido a 120), para la odometría
M_ATRAS = C.V_REVERSA * 0.88 * C.DT


# (01/12/2026 ~18:55, laptop) ACTIVA la V forzada K del desktop: la usuaria pidió "forzar la curva, por más que se
# corrija" (el carro llega torcido de la esquina, retrocede hasta la recta y se va a la izquierda). En el simulador
# con llegada torcida: derecha 82 -> 91 %, izquierda 93 -> 96 %. Para volver: PARAMETROS = dict(PARAMETROS_V10).
PARAMETROS_V10 = dict(PARAMETROS)
PARAMETROS = dict(PARAMETROS_K)
# (01/12/2026 ~21:30, laptop) PRUEBA ELEGIDA POR LA USUARIA: "la literal" = la K + límite de reversa al tocar el
# amarillo (rev_presupuesto 20, post_avance 20, post_bloqueo 6, post_forzar 1). OJO: en el simulador sale mucho peor
# (completa 89 -> 43 %); la pista dijo lo contrario en la #23. Si en la pista se pierde: PARAMETROS = dict(PARAMETROS_K).
# (01/12/2026 ~21:45) la usuaria pidió volver a la versión anterior (v16): la K sin el límite literal.
# PARAMETROS = dict(PARAMETROS_K_FRENO)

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
        self.perdido = 0; self.camino = []; self.plan = []; self.recorrido = 0.0; self.n_extra = 0
        self.n_tronco = 0; self.n_ad = 0; self.n_borde = 0; self.n_post = 0; self.n_rev_v = 0; self.n_post_av = 0
        if hasattr(self.base, "reiniciar"):
            self.base.reiniciar()

    def avisar(self, lado):
        """lado: 1 = rama izquierda, -1 = rama derecha. Empieza la maniobra."""
        self.lado = lado; self.fase = "acercar" if self.acercar_cm else "buscar_atras"; self.n = 0; self.n_fase = 0
        self.ultimo = lado; self.perdido = 0; self.camino = []; self.plan = []; self.recorrido = 0.0; self.n_extra = 0
        self.n_ad = 0; self.n_borde = 0; self.n_post = 0; self.n_rev_v = 0; self.n_post_av = 0

    @property
    def activo(self):
        return self.fase is not None

    def _lado(self, k):
        """El valor de k para la rama pedida: k_der si la rama es la derecha y k_der >= 0."""
        v = getattr(self, k + "_der", -1)
        return v if (self.lado < 0 and v >= 0) else getattr(self, k)

    def _cambiar(self, fase):
        self.fase = fase; self.n_fase = 1

    def _terminar(self):
        self.fase = None
        self.n_post = self.post_bloqueo
        self.n_post_av = self.post_avance
        if hasattr(self.base, "forzar_lado"):      # que el conductor normal busque del lado correcto
            self.base.forzar_lado(self.lado if self.comprometido else self.ultimo)

    def _armar_regreso(self):
        """Pasos para deshacer el camino desde la última lectura con cinta (y un poco más hacia la rama)."""
        plan = []; acum = 0.0
        razon = M_ATRAS / M_ADELANTE                   # un paso atrás recorre esto de un paso adelante
        for d, g in reversed(self.camino):
            acum += razon if d < 0 else 1.0 / razon     # deshacer atrás: fracción de paso adelante; y al revés
            while acum >= 1.0:
                plan.append((-d, g)); acum -= 1.0
        self.plan = plan + [(1, self.lado)] * self.volver_extra
        self.camino = []

    def _bloquear(self, a):
        """post_bloqueo: justo después de la maniobra, no avanzar girando hacia la otra rama."""
        if self.n_post > 0:
            self.n_post -= 1
            d, g = ACTIONS[a]
            if d > 0 and (g == -self.lado or (self.post_forzar and g == 0)):
                return ADELANTE[self.lado if self.post_forzar else 0]
        return a

    def _presupuesto(self, a):
        """rev_presupuesto: desde el aviso, la reversa total es limitada; gastada, avanzar hacia la rama pedida."""
        if self.rev_presupuesto and (self.fase is not None or self.n_post_av > 0) and ACTIONS[a][0] < 0:
            if self.n_rev_v >= self.rev_presupuesto:
                return ADELANTE[self.lado]
            self.n_rev_v += 1
        return a

    def __call__(self, perc):
        if self.fase is None:
            a = self._bloquear(self.base(perc))
            if self.n_post_av > 0:
                a = self._presupuesto(a)
                self.n_post_av -= 1
            return a
        a = self._decidir(perc)
        if self.fase is None:
            a = self._bloquear(a)
        a = self._presupuesto(a)
        d, g = ACTIONS[a]
        self.recorrido += M_ADELANTE if d > 0 else (-M_ATRAS if d < 0 else 0.0)
        self.n_ad += d > 0
        if not perc.is_lost:
            self.camino = []                          # el último negro es aquí
        if d != 0:
            self.camino.append((d, g))
        return a

    def _decidir(self, perc):
        lado = self.lado
        self.n += 1; self.n_fase += 1
        ve_l, ve_r = perc.l >= self.umbral, perc.r >= self.umbral
        if ve_l != ve_r:                            # memoria: qué sensor vio la cinta por última vez
            self.ultimo = 1 if ve_l else -1
        afuera, adentro = (perc.l, perc.r) if lado > 0 else (perc.r, perc.l)

        if self.fase == "acercar":                  # v3) el conductor normal hasta llegar a la V
            if self.recorrido >= (self.acercar_der if (lado < 0 and self.acercar_der) else self.acercar_cm) / 100:
                self._cambiar("entrar"); self.n = 0; self.n_ad = 0
            else:
                return self.base(perc)
        if self.fase == "entrar":                   # v3) girar al tope hacia la rama pedida
            if self.n_fase > self.entrar + (self.entrar_der if lado < 0 else 0):
                self._cambiar("borde")
            else:
                return ADELANTE[lado]
        if self.fase == "volver":                   # v3) deshaciendo el camino hasta el último negro
            if not perc.is_lost:
                self._cambiar("borde"); self.plan = []
            elif self.plan:
                d, g = self.plan.pop(0)
                return ADELANTE[g] if d > 0 else ATRAS[g]
            else:
                self._terminar()
                return self.base(perc)
        tope = self.reversa_max_cm and self.recorrido <= -self.reversa_max_cm / 100
        if tope and self.fase in ("buscar_atras", "atras_tronco", "reversa", "atras_recto"):
            self._cambiar("avance")                 # ya retrocedió lo permitido: forzar el giro hacia la rama
        if self.fase == "buscar_atras":             # 0) en el hueco de la V: atrás recto hasta verla
            if self.n_fase == 1 and not perc.is_lost:   # al empezar ve la cinta: volver recto a la división
                self.n_tronco = self._lado("atras_tronco") + (self.atras_tronco_dos if (ve_l and ve_r) else 0)
                if self.n_tronco > 0:
                    self._cambiar("atras_tronco")
        if self.fase == "atras_tronco":
            if self.n_fase > self.n_tronco:
                self._cambiar("reversa")
            else:
                return ATRAS[0]
        if self.fase == "buscar_atras":
            if not perc.is_lost or self.n_fase > self._lado("buscar_atras"):
                self._cambiar("reversa")
            else:
                return ATRAS[0]
        if self.fase == "reversa":                  # 1) nariz hacia el lado pedido
            if self.n_fase > self._lado("reversa"):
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
            if self.n_fase > self._lado("avance") or (self.cortar and self.n_fase > self.avance_min and en_borde):
                self._cambiar("borde")
            else:
                return ADELANTE[lado]
        if self.fase == "borde":                    # 3) seguir el borde del lado pedido
            if ((self.n_ad if self.ventana_ad else self.n) >= self.ventana and not perc.is_lost
                    and self.n_borde >= self.borde_min):
                self._terminar()
                return self.base(perc)
            if self.n_extra > 0:                    # atras_extra: terminar de ganar ángulo aunque no la vea
                self.n_extra -= 1
                return ATRAS[-lado]                 # nariz hacia la rama pedida
            if perc.is_lost and self.volver and self.camino and not self.perdido:
                self._armar_regreso(); self._cambiar("volver")   # v3: volver al último negro
                d, g = self.plan.pop(0)
                return ADELANTE[g] if d > 0 else ATRAS[g]
            if perc.is_lost:
                self.perdido += 1
                hacia = lado if self.comprometido else (self.ultimo if self.memoria else lado)
                if self.perdido <= self.busca:
                    return ADELANTE[hacia]
                if self.perdido <= self.busca + self.busca_atras:
                    if tope:
                        return ADELANTE[hacia]      # no retroceder más allá del tope: seguir forzando hacia la rama
                    return ATRAS[-hacia]            # nariz hacia donde se vio la cinta
                if self.perdido <= self.busca + self.busca_atras + self.busca_fin:
                    return ADELANTE[hacia]          # busca_fin: no terminar atrás y perdido: seguir hacia la rama
                self._terminar()
                return self.base(perc)
            if self.perdido > self.busca:          # la reencontró retrocediendo: ganar ángulo antes de avanzar
                self.n_extra = self.atras_extra + (self.atras_extra_der if lado < 0 else 0)
            self.perdido = 0
            self.n_borde += 1                       # un paso más siguiendo el borde con la cinta vista
            if afuera >= self.umbral:
                giro = lado             # la cinta sigue hacia afuera: girar hacia el lado pedido
            elif adentro < self.umbral:
                giro = 0 if self.comprometido else -lado   # comprometido: nunca hacia el otro lado
            else:
                giro = 0
            return ADELANTE[giro]
        return self.base(perc)
