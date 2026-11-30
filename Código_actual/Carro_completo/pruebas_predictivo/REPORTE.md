# Conductor predictivo: resultados en el simulador

Fecha: 28/11/2026. Medidas de `config_carro.py` al probar: V = 0,20 m/s (supuesta), dirección
0,10 s al tope y 0,15 s de regreso (supuestas), sensores a 30 cm del eje trasero y a 1,5 cm entre sí,
cinta de 1,8 cm, radio de giro de 33 cm. **100 pistas por escenario**, las mismas pistas para los
tres conductores (comparación pareada). Todos van envueltos en `ConductorConBifurcacion`.
Con 100 pistas, una diferencia de menos de ~8 puntos entre dos conductores puede ser azar.

> **Las medidas reales (14,3° de giro, 0,38 m/s) están en la sección
> [Con las medidas reales](#con-las-medidas-reales), al final.** Lo que sigue es la primera ronda,
> con las medidas supuestas; sus números ya no describen al carro, pero las formas de fallar siguen valiendo.

## Resumen
- **En el simulador sí funciona.** Completa el 90 % de los 44 escenarios en promedio, contra 62 % de la
  regla y 56 % de la tabla Q. En la pista tipo "foto" (la real) pasa de 86 % a **100 %**, y de 89 % a
  **99 %** con medidas aleatorias. En las esquinas encadenadas pasa de 34 % a 82 % (de 30 % a 63 % con
  medidas aleatorias).
- **Lo que más ayuda es la memoria y el giro sostenido**, no tanto la "predicción". La regla casi nunca
  se sale: se queda **atascada** en un ciclo adelante/atrás que no gira (1573 de sus fallas son por tiempo
  agotado). Si el carro se compromete con el lado recordado, cada ida y vuelta suma giro.
- **Estimar el ángulo aporta poco:** 2 puntos con medidas aleatorias (de 82 % a 84 %) y casi nada
  con las nominales. Lo que sí pesa son las dos salvaguardas: detectar huecos y cambiar de lado si
  el lado recordado resulta equivocado.
- **No reduce los microajustes al seguir una recta.** Sigue con 9 a 11 cambios de giro por segundo
  (la regla, 12). Lo que sí baja es la reversa: en "foto" pasa de 28 % a 10 % del tiempo.
- **Falla cuando se compromete con el lado equivocado**, en U angostas y en rectas de menos de 10 cm
  entre esquinas, y en huecos de la cinta justo después de una esquina.

## Cómo funciona (`conductor_predictivo.py`)
1. Mientras ve la línea hace lo mismo que la regla, pero **recuerda** el último lado donde la vio y cuándo
   estuvo centrada por última vez (los dos sensores encima).
2. Cuando la pierde, **estima qué pasó** con esa historia:
   - Si se perdió en ≤ 3 pasos desde que iba centrado, o si ya iba ≥ 4 pasos al tope hacia ese lado, la
     esquina es cerrada y va **directo a reversa**.
   - Si no, la vuelta es suave y **busca adelante al tope** hacia el lado durante 6 pasos.
   - Si venía siguiendo la línea y las dos lecturas cayeron juntas con |e| < 0,3, lo trata como un
     **hueco** y sigue recto 4 pasos.
3. La reversa va con las ruedas al lado contrario, así la nariz gira hacia el lado recordado. Cuando
   vuelve a ver la cinta, avanza **al tope hacia el mismo lado** y lo sostiene aunque un sensor vea cinta
   vieja. Sale cuando la ve centrada o cuando el otro sensor la cruza.
4. **Voltear el lado:** si al retroceder ya deshizo los pasos que avanzó a ciegas, más 6, y no reapareció
   la cinta, el lado recordado estaba mal. Entonces cambia de lado, una vez por maniobra.
5. Solo usa `Percepcion` (`l`, `r`, `e`, `is_lost`, `side`, `last_a`, `e_prev`). Si el envoltorio de
   bifurcación manejó algunos pasos, el conductor lo detecta y toma el lado de `Percepcion`.

Todos los parámetros están en pasos de 0,05 s (con 0,2 m/s, 1 paso = 1 cm).

## Resultados por escenario
**P = predictivo / R = regla / T = tabla Q (`q_tabla.npy`).** En negrita, el mejor en completadas.
"Rama" es la fracción de bifurcaciones en las que tomó la rama pedida.

| Escenario | Completadas | Avance | % reversa | Pasos | Rama pedida |
| --- | --- | --- | --- | --- | --- |
| curvas | **100%** / 88% / 88% | 100% / 93% / 93% | 14% / 28% / 35% | 564 / 597 / 1016 | - |
| curvas (aleatorio) | **90%** / 79% / 71% | 95% / 89% / 84% | 27% / 34% / 39% | 677 / 690 / 1305 | - |
| esquinas | **82%** / 34% / 28% | 90% / 67% / 63% | 44% / 48% / 48% | 285 / 315 / 473 | - |
| esquinas (aleatorio) | **63%** / 30% / 33% | 82% / 65% / 66% | 44% / 49% / 48% | 473 / 372 / 706 | - |
| foto | **100%** / 86% / 74% | 100% / 91% / 86% | 10% / 28% / 36% | 622 / 720 / 985 | 82% / 82% / 89% |
| foto (aleatorio) | **99%** / 89% / 71% | 100% / 94% / 87% | 17% / 29% / 36% | 761 / 871 / 1407 | 82% / 82% / 86% |
| mixta | **96%** / 61% / 53% | 98% / 82% / 79% | 22% / 39% / 42% | 608 / 628 / 949 | 93% / 97% / 96% |
| mixta (aleatorio) | **85%** / 65% / 52% | 92% / 80% / 75% | 30% / 40% / 41% | 730 / 703 / 1150 | 90% / 88% / 92% |
| S 90° | **100%** / **100%** / 95% | 99% / 99% / 95% | 18% / 20% / 36% | 226 / 236 / 371 | - |
| S 90° (aleatorio) | **98%** / 93% / 91% | 98% / 94% / 94% | 29% / 29% / 37% | 333 / 327 / 542 | - |
| S 45° | **100%** / **100%** / **100%** | 99% / 99% / 99% | 0% / 0% / 21% | 166 / 166 / 286 | - |
| S 45° (aleatorio) | **100%** / 94% / 94% | 99% / 96% / 96% | 6% / 8% / 33% | 190 / 190 / 522 | - |
| S 90°/45° | **100%** / 83% / 71% | 99% / 91% / 84% | 24% / 42% / 46% | 233 / 272 / 381 | - |
| S 90°/45° (aleatorio) | **98%** / 84% / 83% | 98% / 90% / 92% | 31% / 42% / 42% | 322 / 416 / 678 | - |
| U angosta (8-12 cm) | **79%** / 1% / 0% | 84% / 35% / 34% | 47% / 50% / 50% | 270 / 457 / - | - |
| U angosta (aleatorio) | **40%** / 1% / 1% | 58% / 35% / 36% | 49% / 50% / 50% | 434 / 397 / 2929 | - |
| recta corta (5-8 cm) | **79%** / 34% / 34% | 89% / 65% / 65% | 46% / 49% / 49% | 162 / 135 / 277 | - |
| recta corta (aleatorio) | **65%** / 42% / 44% | 81% / 68% / 70% | 47% / 48% / 48% | 318 / 415 / 420 | - |
| bif + esquina (a 2-5 cm) | **100%** / 90% / 80% | 100% / 95% / 92% | 10% / 27% / 36% | 429 / 464 / 609 | 96% / 98% / 99% |
| bif + esquina (aleatorio) | **97%** / **96%** / 80% | 98% / 98% / 89% | 17% / 26% / 34% | 520 / 579 / 955 | 94% / 94% / 94% |
| hueco en recta (2-5 cm) | **99%** / 15% / 13% | 98% / 48% / 48% | 28% / 48% / 48% | 454 / 568 / 949 | - |
| hueco en recta (aleatorio) | **84%** / 40% / 40% | 91% / 60% / 66% | 25% / 42% / 45% | 351 / 389 / 1113 | - |
| hueco tras esquina | **100%** / 61% / 68% | 99% / 79% / 81% | 10% / 46% / 45% | 216 / 534 / 628 | - |
| hueco tras esquina (aleatorio) | **85%** / 80% / 84% | 90% / 86% / 90% | 18% / 31% / 39% | 272 / 268 / 721 | - |

"Aleatorio" significa velocidad ±30 %, ángulo de ruedas ±15 %, sensor ±40 %, tiempos de dirección ±50 %,
ruido de hasta 0,05 y 0 o 1 paso de retraso. Las pistas armadas a mano están en `probar_predictivo.py`
(`PISTAS_A_MANO`).

### Sensibilidad (completadas, P / R / T, medidas nominales)
Los parámetros del conductor no se cambiaron: siguen en pasos.

| Velocidad | foto | esquinas |
| --- | --- | --- |
| 0,10 m/s | 100% / 75% / 73% | 78% / 28% / 28% |
| 0,15 m/s | 100% / 75% / 76% | 81% / 29% / 28% |
| 0,20 m/s | 100% / 86% / 74% | 82% / 34% / 28% |
| 0,25 m/s | 100% / 88% / 74% | 83% / 34% / 30% |
| 0,30 m/s | 100% / 91% / 63% | 84% / 36% / 24% |
| 0,35 m/s | 98% / 96% / 74% | 78% / 42% / 30% |

| Tiempos del motor de dirección | foto | esquinas |
| --- | --- | --- |
| x0,5 (0,05 s / 0,075 s) | 100% / 85% / 79% | 81% / 33% / 31% |
| x1 (0,10 s / 0,15 s) | 100% / 86% / 74% | 82% / 34% / 28% |
| x2 | 100% / 82% / 67% | 85% / 29% / 26% |
| x3 (0,30 s / 0,45 s) | 100% / 77% / 68% | 85% / 30% / 31% |

El predictivo casi no depende de la velocidad ni de lo lento que sea el motor de dirección, así que
no hace falta esperar las medidas para probarlo. La regla, en cambio, mejora con más velocidad.

### Bifurcaciones (rama pedida)
El predictivo elige la rama igual que la regla: 82 % en "foto", 90-96 % en "mixta" y "bif + esquina".
Eso es de esperar, porque la rama la decide `ConductorConBifurcacion` y el predictivo solo actúa
si se pierde la línea dentro de la V. La tabla Q acierta un poco más en "foto" (86-89 %).
El 18 % de fallo en la pista "foto" viene del envoltorio, no de este conductor.

### Variantes (completadas promedio)
| Conductor | 4 pistas | Casos a mano | Los 44 | Cambios de giro/s | % reversa | Fallas: salió / al revés / atascado |
| --- | --- | --- | --- | --- | --- | --- |
| **predictivo** | 89% | 89% | **90%** | 11,3 | 27% | 140 / 111 / 193 |
| memoria (solo memoria + giro sostenido) | 86% | 73% | 82% | 11,2 | 25% | 427 / 241 / 128 |
| memoria+ (+ huecos + voltear) | 88% | 88% | 89% | 11,5 | 28% | 37 / 119 / 314 |
| sin voltear | 88% | 78% | 84% | 11,0 | 24% | 390 / 270 / 38 |
| predictivo suave (con tendencia del error) | 88% | 89% | 90% | 12,3 | 27% | 159 / 103 / 190 |
| regla | 66% | 63% | 62% | 12,3 | 37% | 82 / 29 / 1573 |
| tabla Q | 59% | 61% | 56% | 13,6 | 42% | 219 / 36 / 1691 |

Qué aporta cada idea, y qué ideas se descartaron en el ajuste (60 pistas por escenario):
- **Memoria y giro sostenido:** de 62 % a 82 %. Es lo que rompe el ciclo de la regla.
- **Voltear el lado:** de 79 % a 84 % en el ajuste. Corrige el error de recordar el lado equivocado
  (S 90° aleatorio pasa de 80 % a 98 %), pero en la U angosta lo hace ir y venir (U pasa de 97 % a 79 %).
- **Detectar huecos:** con voltear, el hueco en recta pasa de 5 % a 99 % (solo el detector: 38 %). La primera versión revisaba también las
  pérdidas dentro de una maniobra y bajó "foto aleatorio" de 78 % a 53 %. Ahora solo cuenta si venía
  siguiendo la línea al menos 6 pasos; así se confunde con una esquina en solo 2-6 % de las esquinas.
- **Estimar el ángulo (cerrada → reversa, suave → buscar adelante):** comparando memoria+ con
  predictivo, sube de 89 % a 90 % en total y de 82 % a 84 % con medidas aleatorias. Donde más se nota:
  "foto aleatorio" (95 % → 99 %), "hueco en recta aleatorio" (75 % → 84 %) y "recta corta aleatorio"
  (58 % → 65 %).
- **Descartado: retroceder más después de reencontrar la cinta**, fijo o en proporción a los pasos de
  reversa que necesitó (la idea de "medir el ángulo con la reversa"). Bajó el promedio de 69 % a 45 %
  (2 pasos extra), a 25 % (50 % extra) y a 9 % (100 % extra): al retroceder de más vuelve a perder la cinta.
- **Descartado: usar la tendencia del error para soltar el giro antes (`kd`).** No mejoró las
  completadas y **subió** los cambios de giro de 11,3 a 12,3 por segundo.

## Formas en que falla el predictivo
Las imágenes muestran la cinta en gris, el avance en azul y la reversa en rojo; la × marca dónde terminó.
Se generan con `py probar_predictivo.py imagenes`.

0. **Contraste: dónde funciona.** En la misma pista de esquinas, la regla se queda 150 s en un ciclo
   ([ok_regla_atascada.png](ok_regla_atascada.png)) y el predictivo la completa en 14 s
   ([ok_predictivo_misma_pista.png](ok_predictivo_misma_pista.png)).
1. **Un hueco parece una esquina.** Sin el detector de huecos, el carro gira al tope hacia el lado
   recordado y se va ([falla_hueco_sin_deteccion.png](falla_hueco_sin_deteccion.png)). Pasa con la
   variante `memoria` (5 % en "hueco en recta"). El predictivo lo corrige con el detector, pero con
   medidas aleatorias todavía falla 16 de 100.
2. **Recuerda el lado equivocado y se compromete.** Retrocede hacia afuera y nunca reencuentra la cinta
   ([falla_lado_equivocado.png](falla_lado_equivocado.png), variante sin voltear). Pasa en las S
   (izquierda y derecha seguidas). "Voltear el lado" lo corrige casi siempre.
3. **Se sale en esquinas encadenadas.** Cuando dos esquinas suman más de 90° en poco espacio, la maniobra
   se aleja más de 12 cm de la cinta ([falla_busca_adelante.png](falla_busca_adelante.png)). Es la falla
   más común en "esquinas aleatorio" (21 de 100).
4. **Va y viene, o da media vuelta.** Después de voltear el lado o de una maniobra larga, recorre un tramo
   de un lado a otro, o regresa por la pista al revés ([falla_va_y_viene.png](falla_va_y_viene.png)).
   Ocurre en 8 a 10 de cada 100 pistas de "esquinas". La regla casi nunca lo hace (29 en total).
5. **Ciclo sin fin en una U angosta.** Con 8-12 cm entre dos esquinas de 90° (y los sensores 30 cm
   delante del eje trasero), se queda dando vueltas en la primera esquina
   ([falla_ciclo_u.png](falla_ciclo_u.png)). Con medidas aleatorias completa solo 40 %; la regla, 1 %.
6. **Hueco justo después de una esquina.** Ahí las lecturas no caen juntas, así que no se reconoce como
   hueco y maniobra como si fuera esquina ([falla_hueco_tras_esquina.png](falla_hueco_tras_esquina.png)).
   Falla 15 de 100 con medidas aleatorias.

Además hay una limitación del simulador: termina el intento si los sensores se alejan más de 12 cm de la
cinta. El carro real no tiene esa regla, pero en el octágono hay otros tramos de cinta cerca, y una
maniobra larga puede "encontrar" el tramo equivocado. Ese caso no está simulado.

## Recomendación
**Sí vale la pena probarlo en el carro, en lugar de la regla.** Le gana o empata en los 24 escenarios de
pista y no depende de las medidas que todavía faltan. Ajustes recomendados:
1. **Usar la variante `predictivo`** tal como está: `ConductorConBifurcacion(crear("predictivo"), PASOS_BIF)`.
   Hay que llamar `reiniciar()` al empezar cada corrida y llamarlo en **todos** los ciclos.
2. **Agregar un paro por ciclo** en `pi_conducir.py`. El paro de 5 s sin línea no se activa en las
   fallas 4 y 5, porque el carro ve la cinta de vez en cuando. Por ejemplo: detenerse si hace más de 8
   reversas sin quedar centrado ni una vez.
3. **Si la pista real no tiene huecos ni uniones con espacio**, se puede dejar `hueco=0`.
   **Si no tiene U angostas**, mantener `voltear=6`. Si las tiene, probar `voltear=0` (la variante
   "sin voltear" completa 97 % de las U nominales, pero falla más en las S).
4. **Si la velocidad medida queda lejos de 0,2 m/s**, ajustar `busqueda` y `hueco` (están en pasos)
   multiplicándolos por 0,2 / V. En el simulador no hizo falta entre 0,10 y 0,35 m/s.
5. **Para menos microajustes** este conductor no basta. Haría falta otra idea al seguir la línea, por
   ejemplo un tiempo mínimo con la dirección quieta o pulsos cortos al motor de dirección.
6. En la primera prueba real, **ir despacio y registrar** el % de reversa y las maniobras
   (`conductor.cuenta` y `conductor.estimaciones` guardan cuántas hizo y por qué).

## Cómo repetirlo
Los comandos usan las medidas que tenga `config_carro.py` en ese momento. Con las medidas reales,
`todo` e `imagenes` ya no dan los números ni las imágenes de esta primera ronda.
```powershell
py probar_predictivo.py reales --pistas 50   # medidas reales: ~40 min -> resultados_reales.json y _tablas.md
py probar_predictivo.py imagenes --reales    # reales_*.png
py probar_predictivo.py todo --pistas 100    # todos los escenarios y variantes -> resultados.json y resultados_tablas.md
py probar_predictivo.py imagenes             # las imágenes de las formas de fallar (falla_*.png, ok_*.png)
py probar_predictivo.py ajustar              # barrido de parámetros del predictivo
py probar_predictivo.py ver --escenario "U angosta (aleatorio)" --conductor predictivo --semilla 2
py probar_predictivo.py ver --escenario foto --conductor predictivo+v2 --semilla 1   # con bifurcacion_v2
```
Las tablas `_tablas.md` tienen todas las variantes, los cambios de giro por segundo y la causa de cada falla.

## Con las medidas reales

Medidas de `config_carro.py` (28/11/2026):
- **Giro:** ruedas a 14,3°, así que el radio de giro es de **74 cm** al eje trasero (antes, 33 cm).
- **Velocidad:** 0,38 m/s adelante y 0,22 m/s en reversa. Un paso adelante son 1,9 cm y uno en reversa, 1,1 cm.
- **Dirección:** 0,10 s al tope.
- **Modo aleatorio:** velocidad ±20 % y, a la derecha, un tope hasta 30 % más corto.

Se corrieron **50 pistas por escenario**, así que una diferencia de menos de ~10 puntos puede ser azar.
Los resultados completos están en `resultados_reales.json` y `resultados_reales_tablas.md`
(`py probar_predictivo.py reales`).

### Qué cambié
1. **Los parámetros ahora van en centímetros.** Tienen el sufijo `_cm` y se pasan a pasos con
   `V` y `V_REVERSA` de `config_carro.py` (`a_pasos` en `conductor_predictivo.py`). Los valores son los
   de la primera ronda: 6 cm de búsqueda, 4 cm de hueco, etc.
2. **Se corrigió la salvaguarda "voltear".** Como la reversa es más lenta que el avance, ahora cuenta
   1,7 pasos de reversa por cada paso que avanzó a ciegas (`razon_ciego`) para saber cuándo ya deshizo
   el camino. Con los cambios 1 y 2, el predictivo pasa de 80 % a 92 % de completadas en un barrido
   de 8 escenarios. Con los parámetros anteriores, "foto aleatorio" daba 65-72 %; ahora da 98 %.
3. **Se prepara la dirección antes de avanzar (`prep`).** Esto explica el **serrucho**: el motor de
   dirección tarda 4 pasos de tope a tope. Sin esto, después de una reversa corta el primer paso adelante
   se hace con las ruedas todavía al lado contrario, y empeora el rumbo en lugar de corregirlo. El carro
   quedaba en un ciclo de 1 paso adelante y 1 atrás que gira ~0,1° por ciclo, incluso en las rectas.
   Ahora, al final de una reversa corta (≤ 2,2 cm), da 1 paso más hacia atrás con las ruedas ya hacia
   el lado del avance.
   - En "foto", los pasos bajan de ~1900 a **866**, y "foto aleatorio" sube de 92 % a 99 %
     (barrido de 80 pistas).
   - Pierde algo en las esquinas muy cerradas armadas a mano: esquinas aleatorio de 64 % a 55 % y
     U aleatorio de 52 % a 41 %.
   - Con 0,38 m/s también conviene con ruedas de 22° a 30°.
   - **Con 0,2 m/s empeora** (a 30°: esquinas de 83 % a 57 %). Si se baja la velocidad, usar la
     variante `"sin preparar"`.
4. **`forzar_lado(lado)`.** Sirve para que el envoltorio de bifurcación le diga al predictivo hacia
   dónde está la rama.
5. **`bifurcacion_v2.py`** (archivo nuevo): otra forma de elegir la rama. Se explica más abajo.

**Lo que descarté** (barridos de 40 pistas):
- Carreras mínimas de reversa o de avance: bajan de 92 % a entre 0 % y 77 %. Retrocede más allá de la
  cinta y se pierde.
- Buscar adelante más tiempo: con 20 o 40 cm queda en 83 %; sin reversa directa, en 9 %. Con 74 cm de
  radio, los sensores se alejan más de 12 cm antes de reencontrar la cinta en una esquina de 45°.
- Terminar antes el giro sostenido: no cambia nada.
- Preparar 2 o 3 pasos: peor que 1.

### Resultados por escenario (P = predictivo / R = regla / T = tabla Q)
"Rama pedida" cuenta como falla las bifurcaciones a las que no llegó. La tabla Q se entrenó con las
medidas viejas.

| Escenario | Completadas | Avance | % reversa | Pasos | Rama pedida |
| --- | --- | --- | --- | --- | --- |
| curvas | **98%** / 80% / 84% | 98% / 92% / 94% | 53% / 58% / 55% | 1345 / 2316 / 1589 | - |
| curvas (aleatorio) | **86%** / 68% / 78% | 97% / 86% / 88% | 56% / 59% / 56% | 1511 / 1725 / 1613 | - |
| esquinas | **86%** / 26% / 36% | 92% / 64% / 67% | 60% / 62% / 62% | 745 / 614 / 1283 | - |
| esquinas (aleatorio) | **60%** / 22% / 18% | 82% / 64% / 60% | 62% / 63% / 61% | 793 / 506 / 814 | - |
| foto | **100%** / 82% / 90% | 100% / 91% / 95% | 44% / 56% / 52% | 866 / 1864 / 1290 | 53% / 44% / 51% |
| foto (aleatorio) | **98%** / 82% / 50% | 99% / 95% / 76% | 49% / 55% / 54% | 1097 / 1450 / 1181 | 50% / 46% / 35% |
| mixta | **94%** / 58% / 62% | 97% / 79% / 85% | 54% / 58% / 57% | 1312 / 1760 / 1596 | 74% / 53% / 65% |
| mixta (aleatorio) | **84%** / 58% / 44% | 90% / 78% / 70% | 56% / 59% / 57% | 1348 / 1471 / 1436 | 72% / 54% / 58% |
| S 90° | 98% / **100%** / 98% | 97% / 99% / 98% | 56% / 56% / 57% | 597 / 623 / 689 | - |
| S 90° (aleatorio) | 94% / **98%** / 80% | 93% / 98% / 87% | 57% / 56% / 58% | 585 / 570 / 777 | - |
| S 45° | **100%** / **100%** / **100%** | 99% / 99% / 99% | 29% / 45% / 37% | 159 / 302 / 210 | - |
| S 45° (aleatorio) | **100%** / **100%** / 98% | 99% / 99% / 98% | 38% / 45% / 41% | 215 / 288 / 249 | - |
| S 90°/45° | **100%** / 74% / 80% | 99% / 87% / 88% | 53% / 61% / 60% | 390 / 649 / 846 | - |
| S 90°/45° (aleatorio) | **100%** / 84% / 66% | 99% / 92% / 80% | 55% / 60% / 60% | 448 / 534 / 906 | - |
| U angosta | **90%** / 0% / 2% | 93% / 34% / 40% | 62% / 63% / 63% | 927 / - / 2508 | - |
| U angosta (aleatorio) | **44%** / 4% / 2% | 64% / 37% / 37% | 63% / 64% / 63% | 846 / 1668 / 1381 | - |
| recta corta | **80%** / 34% / 38% | 90% / 65% / 67% | 61% / 63% / 63% | 328 / 301 / 470 | - |
| recta corta (aleatorio) | **64%** / 38% / 42% | 80% / 68% / 70% | 62% / 64% / 62% | 317 / 468 / 603 | - |
| bif + esquina | **94%** / **94%** / 90% | 94% / 98% / 96% | 47% / 53% / 51% | 583 / 925 / 787 | 77% / 68% / 81% |
| bif + esquina (aleatorio) | **94%** / **94%** / 70% | 95% / 97% / 85% | 50% / 53% / 52% | 650 / 823 / 856 | 80% / 77% / 77% |
| hueco en recta | 86% / 60% / **98%** | 94% / 74% / 99% | 56% / 60% / 54% | 562 / 648 / 702 | - |
| hueco en recta (aleatorio) | **98%** / 92% / 90% | 98% / 93% / 93% | 52% / 55% / 53% | 518 / 521 / 580 | - |
| hueco tras esquina | **100%** / 78% / 98% | 99% / 90% / 98% | 38% / 58% / 52% | 232 / 505 / 464 | - |
| hueco tras esquina (aleatorio) | **98%** / 84% / 82% | 98% / 91% / 91% | 48% / 58% / 57% | 355 / 513 / 618 | - |

| Conductor | Completadas (24 escenarios) | % reversa | Pasos en foto | Rama: foto / mixta / bif+esquina | Fallas: salió / al revés / atascado |
| --- | --- | --- | --- | --- | --- |
| predictivo | 89% | 53% | 866 | 53% / 74% / 77% | 31 / 35 / 61 |
| sin preparar | 89% | 56% | 1900 | 50% / 65% / 69% | 32 / 21 / 74 |
| memoria+ | 89% | 56% | 1903 | 50% / 65% / 69% | 18 / 21 / 90 |
| predictivo+v2 | 89% | 52% | 860 | 55% / 75% / 83% | 40 / 34 / 61 |
| regla | 67% | 58% | 1864 | 44% / 53% / 68% | 3 / 0 / 392 |
| tabla | 66% | 56% | 1290 | 51% / 65% / 81% | 198 / 17 / 187 |

- **Completa casi todo, pero sigue habiendo mucha reversa: 44 % en "foto" y ~60 % en esquinas.**
  Es geometría: con 74 cm de radio y los sensores 30 cm delante del eje, ninguna esquina de 45° o 90° se
  puede seguir avanzando. Cada esquina requiere una maniobra en 3 tiempos que se repite.
  La reversa ya no está en las rectas: ver [reales_serrucho.png](reales_serrucho.png).
- **"foto" tarda 43 s**, contra 93 s de la regla.
- **Formas de fallar con las medidas reales:**
  - Las mismas de la primera ronda, sobre todo en esquinas encadenadas y U angostas: esquinas
    aleatorio completa 60 % y U aleatorio, 44 %.
  - Además, con el serrucho a veces **se acaban los 150 s** antes de terminar.
  - Ejemplo: [reales_se_sale.png](reales_se_sale.png).

### Bifurcaciones: la rama pedida
- **En "foto", la rama pedida sale ~50 % con cualquier conductor; es decir, al azar.**
  - La V de esa pista empieza 15 cm después de una esquina, así que el carro llega a la V todavía
    haciendo el serrucho de la esquina, desalineado
    ([reales_rama_equivocada.png](reales_rama_equivocada.png)).
  - Además, con 14° los sensores solo pueden desviarse 22° del rumbo, y cada rama de la V sale a 22,5°:
    el carro está justo en el límite.
- **`bifurcacion_v2.ConductorBifurcacionV2`** hace lo siguiente:
  - Sigue el borde con memoria: si los dos sensores quedan sobre blanco y el último que vio cinta fue el
    de afuera, gira hacia la rama pedida y no hacia adentro.
  - Espera a que el carro siga la línea 6 pasos seguidos antes de tomar el control, para no interrumpir
    la maniobra de la esquina.
  - Si pierde la línea dentro de los primeros 45 cm, busca 10 cm adelante hacia el lado correcto.
  - **Resultado:** la rama sube en "mixta" (de 74 % a 75 %) y en "bif + esquina" (de 77 % a 83 %), pero
    en "foto" no pasa de 55 % y completa menos (94 % contra 100 %).
- Ninguna de las variantes que probé subió "foto" por encima de ~55 %: girar al tope antes de la V,
  empujar hacia la rama, buscar siempre hacia la rama pedida, una ventana más larga o más corta.
- **Avisar antes no ayuda**: con aviso a 30 o 50 cm, la rama queda igual y la v2 empeora, porque busca
  demasiado pronto.

| Aviso antes de la V | foto aleatorio: completadas P / v2, rama P / v2 | mixta aleatorio: completadas P / v2, rama P / v2 |
| --- | --- | --- |
| 15 cm | 98% / 94%, rama 50% / 50% | 84% / 88%, rama 72% / 77% |
| 30 cm | 100% / 86%, rama 55% / 46% | 84% / 90%, rama 71% / 78% |
| 50 cm | 98% / 62%, rama 50% / 41% | 80% / 78%, rama 55% / 68% |

- **Con 14° conviene seguir usando `ConductorConBifurcacion` (el de `comun.py`) con el predictivo.**
  La v2 vale la pena si se aumenta el ángulo de las ruedas: con 26° acierta **89 %** de las ramas en
  "foto" y completa 98 %, contra 77 % de rama del original (tabla siguiente).

### ¿Bajar la velocidad o dar más ángulo a las ruedas?
Pista "foto", medidas nominales. La columna "Rama" compara el predictivo con el envoltorio original y
con la v2 (entre paréntesis, cuánto completa la v2).

| Ruedas (radio de giro) | Completadas P / R | Pasos P / R | % reversa P | Rama P / v2 (completadas v2) |
| --- | --- | --- | --- | --- |
| 14,3° (75 cm) | 100% / 82% | 866 (43 s) / 1864 | 44% | 53% / 55% (94%) |
| 18° (58 cm) | 100% / 82% | 646 (32 s) / 1417 | 37% | 57% / 55% (90%) |
| 22° (47 cm) | 100% / 82% | 520 (26 s) / 1119 | 31% | 65% / 71% (92%) |
| 26° (39 cm) | 100% / 84% | 450 (22 s) / 902 | 26% | 77% / 89% (98%) |
| 30° (33 cm) | 98% / 90% | 476 (24 s) / 845 | 29% | 80% / 89% (98%) |

| Velocidad | Completadas P / R | Pasos P / R | % reversa P | Rama P / v2 (completadas v2) |
| --- | --- | --- | --- | --- |
| 0,15 m/s | 98% / 8% | 1960 (98 s) / 2765 | 42% | 55% / 44% (64%) |
| 0,20 m/s | 100% / 28% | 1506 (75 s) / 2507 | 42% | 54% / 45% (72%) |
| 0,25 m/s | 100% / 56% | 1211 (61 s) / 2392 | 42% | 55% / 44% (68%) |
| 0,30 m/s | 100% / 80% | 1041 (52 s) / 2234 | 42% | 53% / 50% (84%) |
| 0,38 m/s | 100% / 82% | 866 (43 s) / 1864 | 44% | 53% / 55% (94%) |

| Velocidad + ruedas | Completadas P / R | Pasos P / R | % reversa P | Rama P / v2 (completadas v2) |
| --- | --- | --- | --- | --- |
| 0,25 m/s + 22° | 100% / 80% | 723 (36 s) / 1421 | 28% | 63% / 67% (80%) |
| 0,25 m/s + 22° (aleatorio) | 98% / 82% | 782 (39 s) / 1379 | 32% | 64% / 66% (86%) |
| 0,30 m/s + 22° | 100% / 80% | 619 (31 s) / 1318 | 29% | 62% / 71% (90%) |
| 0,30 m/s + 22° (aleatorio) | 98% / 86% | 703 (35 s) / 1291 | 34% | 62% / 63% (88%) |
| 0,25 m/s + 30° | 100% / 82% | 556 (28 s) / 981 | 17% | 77% / 89% (94%) |
| 0,25 m/s + 30° (aleatorio) | 98% / 86% | 635 (32 s) / 1127 | 24% | 72% / 78% (92%) |

- **Más ángulo de ruedas es el cambio que más ayuda.**
  - Con 22° (radio de 47 cm), "foto" tarda la mitad (26 s contra 43 s), la reversa baja de 44 % a 31 %
    y la rama sube a 65-71 %.
  - Con 26° o más (radio de 39 cm o menos), la reversa queda en ~26 % y la rama en 89 % con la v2.
  - Hasta 18° ya se nota (32 s).
- **Bajar la velocidad no ayuda al predictivo.** Completa 98-100 % a cualquier velocidad, la rama no
  mejora y solo tarda más (61 s a 0,25 m/s). A la regla incluso la empeora (56 % a 0,25 m/s, 8 % a
  0,15 m/s). No recomiendo bajar el PWM para seguir la línea. Si se baja por otra razón, probar la
  variante `"sin preparar"`; no la comparé en "foto" a baja velocidad.
- Con 0,25 m/s y 30°, la reversa baja a 17-24 %. Es la mejor combinación que probé, pero lo que más
  pesa es el ángulo.

### Recomendación con las medidas reales
1. **Software, ya:** usar `ConductorConBifurcacion(crear("predictivo"), PASOS_BIF)`, con el envoltorio
   original. Completa 100 % de "foto" (98 % con variación) en ~43 s, contra 82 % y 93 s de la regla.
   Sigue haciendo falta el paro por ciclo de la primera ronda.
2. **Mecánico, si se puede:** que las ruedas giren **al menos 22°, idealmente 26-30°**. Así baja mucho
   la reversa y el tiempo, y elegir la rama pasa a ser confiable, usando `bifurcacion_v2`.
3. **Pista:** si no se puede cambiar el ángulo, ayudaría que la V no empiece justo después de una esquina.
   Con 14°, el carro llega a la V desalineado y elige la rama al azar.
4. **No bajar el PWM** para mejorar el seguimiento: en el simulador no ayuda.

## Resumen corto
- **Con las medidas reales, el predictivo completa 89 %** de los 24 escenarios de pista: "foto" 100 %,
  "foto aleatorio" 98 % y "mixta aleatorio" 84 %. La regla completa 67 %. Para eso hubo que pasar los
  parámetros a cm, contar bien la reversa (más lenta) y preparar la dirección antes de avanzar.
- **"foto" tarda 43 s en vez de 93 s.** La reversa baja de 56 % a 44 %; no baja más porque, con 74 cm de
  radio, cada esquina exige una maniobra en 3 tiempos.
- **La rama pedida sigue al azar en "foto" (~50 %).** La V llega justo después de una esquina y con 14° el
  carro no alcanza a alinearse. `bifurcacion_v2.py` mejora "mixta" y "bif + esquina", pero no "foto", y
  avisar antes no ayuda.
- **Más ángulo de ruedas lo arregla casi todo:** con 26°, "foto" tarda 22 s, la reversa baja a 26 % y la
  rama sube a 89 % con la v2. Bajar la velocidad no ayuda.
