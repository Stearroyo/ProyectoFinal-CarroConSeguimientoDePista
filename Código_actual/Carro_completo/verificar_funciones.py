"""Verifica que el código conserve TODAS las funcionalidades acordadas (ver VERSIONES.md).

    py verificar_funciones.py        # debe terminar con "TODO OK"; si algo falla, NO publicar ni subir a la Pi

Se corre antes de cada commit/push y antes de subir a la Pi.
Si una funcionalidad cambia A PROPÓSITO (con permiso de la usuaria), se actualiza aquí y en VERSIONES.md en el mismo commit.
"""
import inspect
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
os.chdir(AQUI)

fallas = []


def chequeo(nombre, cond, detalle=""):
    print(f"  {'OK   ' if cond else 'FALLA'} {nombre}" + (f"  ({detalle})" if detalle and not cond else ""))
    if not cond:
        fallas.append(nombre)


import config_carro as C  # noqa: E402
import config_colores as CC  # noqa: E402
import pi_conducir as P  # noqa: E402
import pi_hardware as H  # noqa: E402
import bifurcacion_decidida as BD  # noqa: E402
from conductor_predictivo import crear  # noqa: E402
from pi_hardware import AMARILLO  # noqa: E402

R, V, A, Y, B = P.ROJO, P.VERDE, P.AZUL, AMARILLO, 0


def contar(seq, avance=0.0167):
    """seq: lista de (color, avance_m). Devuelve los colores contados."""
    k = P.ContadorColores(); out = []
    for c, av in seq:
        x = k.leer(c, av)
        if x is not None:
            out.append(x)
    return out


def marca(c, n=5, av=0.0167):
    return [(c, av)] * n + [(B, av)] * 6


print("F1. Regla de colores (pedido de la usuaria: cuenta siempre; el mismo color no se recuenta hasta otro)")
chequeo("F1a mismo color dos veces seguidas = 1 cuenta", contar(marca(Y) + marca(Y)) == [Y])
chequeo("F1b otro color en medio = se vuelve a contar", contar(marca(Y) + [(B, 0.0167)] * 20 + marca(V) + [(B, 0.0167)] * 20 + marca(Y)) == [Y, V, Y])
chequeo("F1c cuenta también en reversa", contar([(c, -0.0097) for c, _ in marca(A)]) == [A])
chequeo("F1d borde rojo de la marca amarilla no cuenta como rojo (marca completa)",
        contar(marca(Y) + [(B, 0.0167)] * 20 + [(R, 0.0167)] * 2 + [(Y, 0.0167)] * 4 + [(B, 0.0167)] * 6) == [Y])
chequeo("F1e color falso tras retroceder junto a la marca anterior no rompe la regla (10 cm / 8 s)",
        contar(marca(Y) + [(B, -0.0097)] * 25 + marca(V, 3, -0.0097) + [(B, 0.0167)] * 10 + marca(Y)) == [Y])
chequeo("F1f lectura suelta de 1 = ruido", contar([(V, 0.0167)] + [(B, 0.0167)] * 6) == [])
chequeo("F1g constantes", (P.LECTURAS_COLOR, P.BLANCO_ENTRE) == (2, 3), f"{P.LECTURAS_COLOR}, {P.BLANCO_ENTRE}")

print("F2. Verde: retroceder 3 s siguiendo la cinta, lento, y volver al último negro si la pasa (alternativa: por el camino, seguido)")
chequeo("F2a RETROCEDER_SEG = 3,0 (requisito del proyecto)", CC.RETROCEDER_SEG == 3.0, CC.RETROCEDER_SEG)
chequeo("F2b RetrocesoVerde existe con VOLVER_EXTRA y RETRO_PERDIDA", hasattr(P, "RetrocesoVerde") and P.VOLVER_EXTRA >= 1 and P.RETRO_PERDIDA >= 8)


class _Perc:
    def __init__(self, lost, e=0.0, side=1):
        self.is_lost, self.e, self.side = lost, e, side


rv = P.RetrocesoVerde()
acc = [rv.paso(_Perc(False, -0.5), i) for i in range(3)] + [rv.paso(_Perc(True, side=-1), 3 + i) for i in range(3)]
adelante = [a for a in acc if a and P.ACTIONS[a[0]][0] > 0]
chequeo("F2c si pasa la cinta, vuelve hacia adelante (deshace el camino)", len(adelante) > 0)
chequeo("F2d la reversa del verde usa la reversa lenta del ESP32", all(a[1] for a in acc[:3]))

# (01/12/2026, desktop, pedido de la usuaria tras las corridas #13 y #18: la reversa de 3 s tiene que ser SEGUIDA)
# alternativa lista: retroceder por el camino por donde vino (retroceso_camino.RetrocesoCamino, VERDE_MODO = "camino").
# Por defecto sigue "retroceso" (RetrocesoVerde): en el simulador "camino" completa 1-2,5 pts menos (pruebas_verde/RESUMEN.md)
import retroceso_camino as RCam  # noqa: E402
chequeo("F2e VERDE_MODO válido y RetrocesoCamino disponible con el historial de acciones",
        P.VERDE_MODO in ("camino", "retroceso") and getattr(RCam.RetrocesoCamino, "USA_HISTORIAL", False)
        and RCam.HISTORIAL_MAX >= 60, P.VERDE_MODO)
hist = [(1, 0)] * 40 + [(-1, 1)] * 5 + [(1, -1)] * 30            # como llega en la #18: adelante-der y se pierde
rc = RCam.RetrocesoCamino(hist)
# los sensores como en la #18: perdida, cruza la cinta de un sensor al otro, perdida otra vez...
lect = ([_Perc(True, side=-1)] * 15 + [_Perc(False, -0.4, -1), _Perc(False, 0.9, 1)] + [_Perc(True, side=1)] * 10) * 3
lect = (lect + [_Perc(True, side=1)] * 60)[:60]
pasos_v = [rc.paso(p, i, tiempo_acabado=i >= 58) for i, p in enumerate(lect)]
dados = [x for x in pasos_v[:58] if x is not None]      # los 3 s (después puede buscar adelante: F2j)
chequeo("F2f la reversa del verde es SEGUIDA: 58 pasos (3 s menos la pausa de giro), todos atrás y lentos, aunque cruce la cinta",
        len(dados) >= 55 and all(P.ACTIONS[x[0]][0] < 0 and x[1] for x in dados), f"{len(dados)} pasos")
chequeo("F2g el camino deshace el giro (adelante-der -> atrás-der)", P.ACTIONS[dados[0][0]] == (-1, -1), P.ACTIONS[dados[0][0]])

_fp = inspect.getsource(P)
chequeo("F2h si se pega en el verde: el empujón va ANTES que la reversa lenta, sigue a la velocidad normal y hay seguro de tiempo",
        _fp.index("elif empuje:") < _fp.index("elif lenta and hasattr(act, \"reversa_lenta\")") and "retro_rapida" in _fp
        and getattr(P, "RETRO_TOPE_SEG", 0) > 0)

rc2 = RCam.RetrocesoCamino(hist)
fin = [rc2.paso(_Perc(True, side=1), 100 + i, tiempo_acabado=True) for i in range(3)]
fin_c = rc2.paso(_Perc(False, 0.0), 103, tiempo_acabado=True), rc2.paso(_Perc(False, 0.0), 104, tiempo_acabado=True)
chequeo("F2j v26: al terminar los 3 s sin la cinta centrada avanza hacia donde la vio y termina al tenerla centrada",
        RCam.FIN_CENTRADA == 1 and all(x and P.ACTIONS[x[0]] == (1, 1) for x in fin) and fin_c[1] is None)
chequeo("F2i cambiar velocidad dura 3 s y vuelve sola a la 1 (pedido 02/12)",
        getattr(CC, "CAMBIO_VELOCIDAD_SEG", 0) == 3.0 and "velocidad_hasta" in inspect.getsource(P))

print("F3. Conductor como corre en la Pi")
c = crear("predictivo", busqueda=C.BUSQUEDA_PI, inercia=0)
chequeo("F3a tope de reversa <= 15 (pedido)", c.max_reversa <= 15, c.max_reversa)
chequeo("F3b inercia 0 en la Pi (ESPERA_GIRO > 0)", C.ESPERA_GIRO > 0 and c.inercia == 0)
chequeo("F3c deshacer apagado (+60 % de reversa)", getattr(c, "deshacer", 0) == 0)
chequeo("F3d ciclo_seguir <= 3 (más alto empeora mucho)", getattr(c, "ciclo_seguir", 3) <= 3)

print("F4. Bifurcación (V medida: al contar el amarillo los sensores ya están DENTRO de la V)")
chequeo("F4a acercar_cm = 0 (la v3 con 31 cm daba derecha 3 %)", BD.PARAMETROS.get("acercar_cm", 0) == 0, BD.PARAMETROS.get("acercar_cm"))
chequeo("F4b comprometido = 1", BD.PARAMETROS["comprometido"] == 1)
chequeo("F4c volver = 0 en la V", BD.PARAMETROS.get("volver", 0) == 0)
chequeo("F4d v24: V a la derecha con reversa CORTA (pedido de la usuaria): fija, <= 14 pasos atrás, tope 18, umbral 0,25",
        BD.PARAMETROS.get("fija_der", 0) == 1 and BD.PARAMETROS.get("fija_rev", 99) <= 14
        and BD.PARAMETROS.get("rev_presupuesto", 0) == 18 and BD.PARAMETROS.get("umbral", 1) <= 0.25)

print("F5. Seguridad y recuperación en la Pi")
chequeo("F5a reinicio del ESP32 si deja de mandar lecturas", hasattr(H.ESP, "reiniciar_esp") and P.ESPERA_REINICIO_SEG >= 0.5)
chequeo("F5b sin límite de tiempo (se para con Detener)", C.TIEMPO_MAX_SEG == 0, C.TIEMPO_MAX_SEG)
chequeo("F5c para tras 12 s sin línea", C.PARO_SIN_LINEA_SEG == 12.0, C.PARO_SIN_LINEA_SEG)
chequeo("F5d detector de PEGADO y empujón", all(hasattr(P, k) for k in ("PEGADO_PASOS", "PEGADO_CRUDO", "EMPUJE_PASOS")))
chequeo("F5d2 el detector de PEGADO usa la calibración (no se activa en una recta sobre la cinta)",
        hasattr(P, "PEGADO_MEDIAS") and "cal.normalizar((sum(li)" in inspect.getsource(P))
chequeo("F5e velocidad 2 (rojo) solo en rectas", hasattr(P, "V2_PASOS") and hasattr(P, "V2_ERROR"))
chequeo("F5f pausa de giro antes de cambiar de sentido", C.ESPERA_GIRO >= 1)
chequeo("F5g ajuste de luz apagado", C.AJUSTE_LUZ is False)
fuente = inspect.getsource(P)
chequeo("F5h colores se cuentan con odometría (leer(color, avance))", "contador_colores.leer(color, avance)" in fuente)
fuentes = "".join(open(f, encoding="utf-8").read() for f in ("pi_conducir.py", "pi_hardware.py", "interfaz_carro.py"))
chequeo("F5i tiempos con reloj monótono (time.monotonic, no time.time)", "time.time()" not in fuentes)

print()
if fallas:
    print(f"HAY {len(fallas)} FALLAS: {', '.join(fallas)}. NO publicar ni subir a la Pi.")
    sys.exit(1)
print("TODO OK")
