"""Lectura de la cinta que se ajusta sola a los cambios de luz (30/11/2026).

Los TCRT5000 leen la cinta negra más débil cuando hay más luz infrarroja en el ambiente (sol, focos): con la
calibración fija, la cinta completa puede dar 0,6 en vez de 1,0 y el conductor cree que la ve "a medias" (y
pasa al revés si se oscurece). Aquí cada sensor recuerda sus lecturas crudas de los últimos `ventana` pasos y
usa como "negro" un valor alto de esa ventana (lo más oscuro que vio hace poco) y como "blanco" uno bajo, sin
salirse de un rango alrededor de la calibración:

  negro_dinámico entre  piso_negro x (negro calibrado - blanco)  y  el negro calibrado
  blanco_dinámico entre el blanco calibrado  y  blanco + techo_blanco x (negro - blanco)

Si la luz no cambia, el negro dinámico queda igual al calibrado (los sensores pasan seguido por la cinta
completa), así que la lectura es la misma de siempre.

Uso:
    luz = AdaptadorLuz(cal.datos)          # cal = pi_hardware.Calibracion
    izq, der = luz.normalizar(crudo)       # en lugar de cal.normalizar(crudo)
"""
from collections import deque


class _Sensor:
    def __init__(self, blanco, negro, ventana, piso_negro, techo_blanco, percentil):
        self.b0, self.n0 = float(blanco), float(negro)
        self.hist = deque(maxlen=ventana)
        self.piso_negro, self.techo_blanco, self.percentil = piso_negro, techo_blanco, percentil
        self.b, self.n = self.b0, self.n0
        self.cuenta = 0

    def _recalcular(self):
        if len(self.hist) < 20:
            return
        orden = sorted(self.hist)
        k = max(0, min(len(orden) - 1, int(self.percentil * (len(orden) - 1))))
        alto, bajo = orden[k], orden[len(orden) - 1 - k]
        rango = self.n0 - self.b0
        if rango > 0:      # negro > blanco (lo normal en este carro)
            n = min(self.n0, max(self.b0 + self.piso_negro * rango, alto))
            b = max(self.b0, min(self.b0 + self.techo_blanco * rango, bajo))
        else:              # sensor al revés: negro < blanco
            n = max(self.n0, min(self.b0 + self.piso_negro * rango, bajo))
            b = min(self.b0, max(self.b0 + self.techo_blanco * rango, alto))
        self.n, self.b = n, b

    def normalizar(self, v):
        self.hist.append(v)
        self.cuenta += 1
        if self.cuenta % 10 == 0:          # recalcular cada 0,5 s basta
            self._recalcular()
        x = (v - self.b) / (self.n - self.b) if self.n != self.b else 0.0
        return min(1.0, max(0.0, x))


class AdaptadorLuz:
    def __init__(self, datos_cal, ventana=400, piso_negro=0.40, techo_blanco=0.15, percentil=0.98):
        self.sens = [_Sensor(datos_cal[k]["blanco"], datos_cal[k]["negro"], ventana, piso_negro, techo_blanco,
                             percentil) for k in ("izq", "der")]

    def normalizar(self, crudo):
        return tuple(s.normalizar(v) for s, v in zip(self.sens, crudo))

    def estado(self):
        """(blanco, negro) dinámicos de cada sensor, para el registro."""
        return [(round(s.b), round(s.n)) for s in self.sens]
