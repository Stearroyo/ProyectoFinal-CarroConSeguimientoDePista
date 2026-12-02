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
                  rev_presupuesto=0, post_avance=0, post_forzar=0,
                  reversa_ver=0, reversa_ver_min=4, reversa_ver_extra=1, busca_ciclos=0, busca_atras_ciclo=6, busca_ciclo_recto=0,
                  fija_der=0, fija_rev=6, fija_av_min=4, fija_av_max=30, fija_tras=6, fija_si_perdido=0)
# fija_si_perdido = 1: la maniobra fija solo si al empezar (primer paso tras responder la rama) el carro está PERDIDO (como
#   en las 5 corridas de la pista #48-#52); si ve la cinta, hace la maniobra normal (la K). 0 = siempre la fija.
# fija_der (02/12/2026, desktop; IDEA DE LA USUARIA: "por la posición de la curva el carro siempre queda adentro de la V y
#   más hacia la izquierda. Forzar reversa con el fondillo hacia la izquierda (la punta hacia la derecha), con un límite
#   duro, y luego irse a la derecha hasta topar línea, sin correcciones; si toca la línea, seguir empujando a la derecha,
#   nunca a la izquierda"). fija_der = 1: pidiendo la DERECHA (la izquierda no cambia) la maniobra es:
#     1) fija_rev pasos ATRÁS con la nariz hacia la derecha (tope duro, sin mirar los sensores);
#     2) ADELANTE al tope a la derecha hasta tocar la cinta (al menos fija_av_min pasos, como mucho fija_av_max);
#     3) fija_tras pasos más ADELANTE a la derecha aunque ya la vea;
#     4) sigue el borde derecho como siempre (comprometido: nunca a la izquierda). Con busca_atras 0 + busca_fin y
#        post_bloqueo + post_forzar tampoco camina para atrás ni gira a la izquierda al terminar. 0 = como antes.
# reversa_ver / busca_ciclos (02/12/2026, laptop, corridas #48-#51 con video: 2 V a la derecha bien y 2 mal). Por defecto
#   0 = como antes.
#   reversa_ver = 1: la `reversa` (nariz hacia la rama) deja de ser a ciegas: si los sensores VEN la cinta después de
#     `reversa_ver_min` pasos, retrocede solo `reversa_ver_extra` pasos más y pasa al avance. En las buenas (#48, #51) la
#     cinta aparecía en los pasos 10-12 de 12 (justo al final); en las malas (#49, #50) en el paso 7 y seguía 4-5 pasos
#     más, cruzaba la línea y el avance a la derecha (16 pasos) no tocaba la rama.
#   busca_ciclos > 0: si pierde la cinta siguiendo el borde, en vez de `busca` adelante + `busca_atras` (18) atrás y
#     terminar perdido (el conductor normal hacía 1 adelante + 15 atrás en bucle y se iba hasta antes del amarillo), hace
#     `busca_ciclos` ciclos de `busca` pasos ADELANTE hacia la rama + `busca_atras_ciclo` pasos ATRÁS con la nariz hacia la
#     rama (vuelta de 3 puntos que va girando el carro hacia el lado pedido, sin irse para atrás). Respeta reversa_max_cm.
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
# (02/12/2026, laptop) K2 = K + reversa hasta ver la cinta + búsqueda en ciclos hacia la rama (ver arriba). ACTIVA a pedido
#   de la usuaria para probar en la pista mientras el desktop la valida y la afina. Para volver a la K (v19):
#   PARAMETROS = dict(PARAMETROS_K).
#   Simulador (1500 vueltas): K der 95,2 %; K + reversa_ver (min 6) der 93,6 %, completa 91,6 -> 92,4 %; los ciclos de
#   búsqueda bajan la derecha a 77-87 %: quedan APAGADOS (busca_ciclos = 0) para que el desktop los afine.
PARAMETROS_K2 = dict(PARAMETROS_K, reversa_ver=1, reversa_ver_min=6, reversa_ver_extra=1, busca_ciclos=0)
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
# (02/12/2026, DESKTOP) MANIOBRA FIJA A LA DERECHA (idea de la usuaria; buscar_v_fija.py, pruebas_v_fija/RESUMEN.md). NO
#   activa (la v19 está congelada; decide la laptop). Solo actúa al contar el amarillo pidiendo la DERECHA (la izquierda y
#   las curvas normales no cambian): 23 pasos atrás con la nariz a la derecha (tope duro), adelante al tope a la derecha
#   hasta tocar la cinta, 13 pasos más empujando a la derecha, y sigue el borde derecho. Simulador recalibrado (llegada
#   como en la pista: perdido, corrido 3-7 cm a la izquierda): derecha K 53 % -> 74 % (duro 47 -> 59 %), K2 40 %;
#   centrado 94 -> 91 %; izquierda 88 -> 87 %. Para probarlo: PARAMETROS = dict(PARAMETROS_FIJA).
PARAMETROS_FIJA = dict(PARAMETROS_K, fija_der=1, fija_rev=23, fija_av_min=1, fija_av_max=52, fija_tras=13, ventana=54, busca=2,
                       post_bloqueo=1)
# (02/12/2026 ~12:15, laptop) v22 ACTIVA: la FIJA del desktop solo cuando el carro llega PERDIDO a la V (como en las 5
#   corridas #48-#52); si llega viendo la cinta, la K. Simulador del desktop con la llegada de la pista: derecha K2 40 % ->
#   FIJA 74 %. Para volver: v21 = dict(PARAMETROS_K2); v19 = dict(PARAMETROS_K).
# (02/12/2026 ~12:40 y ~13:30, DESKTOP) PEDIDO DE LA USUARIA tras los videos 11:29-11:47 ("no entiendo la necesidad de esa
#   reversa"; "no es sin reversa, es con una reversa reducida"): la V a la DERECHA con reversa CORTA. NO activa (decide la
#   laptop). La primera versión (12:40) tenía un error del desktop: tras tocar la línea seguía empujando a la derecha 8 pasos y
#   durante 40 pasos prohibía corregir a la izquierda; como la rama derecha queda PARALELA al tronco, el carro la tocaba a ~15°
#   y la cruzaba hacia afuera (der 2 %). Corregida: siempre que pide la derecha (también llegando sobre la línea): 14 pasos
#   atrás (~13 cm) con la nariz a la derecha, adelante a la derecha hasta tocar la línea (6-17 pasos), 3 más empujando, y
#   después sigue la línea normal (puede corregir a la izquierda); tope de 18 pasos de reversa desde el amarillo; umbral 0,25.
#   Simulador (10.000 vueltas, llegando recto como en los videos): derecha 69 % con ~13 cm atrás vs K 94 % con ~25 cm y v22
#   89 % con ~29 cm; con 6 pasos atrás 37 %. Ver INFORME_DESKTOP 02/12 ~13:30. Para probarlo: PARAMETROS = dict(PARAMETROS_SIN_REVERSA).
PARAMETROS_SIN_REVERSA = dict(PARAMETROS_K, fija_der=1, fija_si_perdido=0, umbral=0.25, post_forzar=0, fija_rev=14,
                              fija_av_min=6, fija_av_max=17, fija_tras=3, busca=3, busca_atras=2, busca_fin=0, ventana=39,
                              post_bloqueo=3, rev_presupuesto=18)
PARAMETROS_REVERSA_CORTA = PARAMETROS_SIN_REVERSA
# (02/12/2026 ~13:45, laptop) v23 ACTIVA: la v22 + umbral 0,25 (recomendación 1 del desktop, 13:30: con la calibración de
#   hoy la cinta se lee 0,31-0,36 y con 0,376 la maniobra no la veía y buscaba hacia atrás). Siguiente opción si igual
#   retrocede de más: PARAMETROS = dict(PARAMETROS_SIN_REVERSA). Volver: v22 sin umbral, v19 = dict(PARAMETROS_K).
PARAMETROS_V23 = dict(PARAMETROS_FIJA, fija_si_perdido=1, umbral=0.25)
# (02/12/2026, laptop) v24 ACTIVA a pedido de la usuaria ("activa la reversa corta"): la V a la derecha con reversa CORTA
#   (~13 cm, tope 18 pasos desde el amarillo) del desktop. Simulador: der 69 % (v22/v23 ~89 %) llegando recto; decide la
#   pista. Volver: v23 = dict(PARAMETROS_V23); v19 = dict(PARAMETROS_K).
PARAMETROS = dict(PARAMETROS_REVERSA_CORTA)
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
        self.n_ver = -1; self.busca_en_atras = False
        if hasattr(self.base, "reiniciar"):
            self.base.reiniciar()

    def avisar(self, lado):
        """lado: 1 = rama izquierda, -1 = rama derecha. Empieza la maniobra."""
        self.lado = lado; self.fase = "acercar" if self.acercar_cm else "buscar_atras"; self.n = 0; self.n_fase = 0
        if self.fija_der and lado < 0:
            self.fase = "fija_atras"                # la maniobra fija a la derecha (idea de la usuaria)
        self.ultimo = lado; self.perdido = 0; self.camino = []; self.plan = []; self.recorrido = 0.0; self.n_extra = 0
        self.n_ad = 0; self.n_borde = 0; self.n_post = 0; self.n_rev_v = 0; self.n_post_av = 0
        self.n_ver = -1; self.busca_en_atras = False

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

        if self.fase == "fija_atras" and self.n_fase == 1 and self.fija_si_perdido and not perc.is_lost:
            self.fase = "acercar" if self.acercar_cm else "buscar_atras"   # ve la cinta: la maniobra normal
        if self.fase == "fija_atras":               # fija 1) atrás con la nariz hacia la rama, tope duro
            if self.n_fase > self.fija_rev:
                self._cambiar("fija_av")
            else:
                return ATRAS[-lado]
        if self.fase == "fija_av":                  # fija 2) al tope hacia la rama hasta tocar la cinta
            if (not perc.is_lost and self.n_fase > self.fija_av_min) or self.n_fase > self.fija_av_max:
                self._cambiar("fija_empuje")
            else:
                return ADELANTE[lado]
        if self.fase == "fija_empuje":              # fija 3) seguir empujando hacia la rama aunque la vea
            if self.n_fase > self.fija_tras:
                self._cambiar("borde")
            else:
                return ADELANTE[lado]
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
            if self.reversa_ver and self.n_ver < 0 and not perc.is_lost and self.n_fase > self.reversa_ver_min:
                self.n_ver = 0                      # reversa_ver: ya la ve; solo unos pasos más
            if self.n_ver >= 0:
                self.n_ver += 1
            if self.n_fase > self._lado("reversa") or self.n_ver > self.reversa_ver_extra:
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
                if self.busca_ciclos:               # ciclos cortos adelante/atrás girando hacia la rama
                    ciclo = self.busca + self.busca_atras_ciclo
                    k = self.perdido - 1
                    self.busca_en_atras = False
                    if k < ciclo * self.busca_ciclos:
                        if k % ciclo < self.busca or tope:
                            return ADELANTE[hacia]
                        self.busca_en_atras = True
                        return ATRAS[0 if self.busca_ciclo_recto else -hacia]
                    if k < ciclo * self.busca_ciclos + self.busca_fin:
                        return ADELANTE[hacia]
                    self._terminar()
                    return self.base(perc)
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
            if (self.busca_en_atras if self.busca_ciclos else self.perdido > self.busca):   # la reencontró retrocediendo:
                self.n_extra = self.atras_extra + (self.atras_extra_der if lado < 0 else 0)   # ganar ángulo
            self.perdido = 0; self.busca_en_atras = False
            self.n_borde += 1                       # un paso más siguiendo el borde con la cinta vista
            if afuera >= self.umbral:
                giro = lado             # la cinta sigue hacia afuera: girar hacia el lado pedido
            elif adentro < self.umbral:
                giro = 0 if self.comprometido else -lado   # comprometido: nunca hacia el otro lado
            else:
                giro = 0
            return ADELANTE[giro]
        return self.base(perc)
