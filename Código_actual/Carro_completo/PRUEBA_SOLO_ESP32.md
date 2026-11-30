# Prueba en pista solo con el ESP32 (sin Raspberry Pi)

El ESP32 sigue la cinta solo, con el **conductor predictivo** (el que mejor salió en el simulador).
No sabe cómo es la pista: solo usa los dos sensores.

## 1. Cargar el programa
1. En Arduino IDE abrir `esp32\carrito_solo\carrito_solo.ino` (se abren dos pestañas: `carrito_solo` y `conductor.h`).
2. Placa **ESP32 Dev Module**, puerto **COM3** (o el que aparezca).
3. Subir (flecha →). Si dice que el puerto está ocupado, cerrar el Monitor Serie y volver a subir.
4. Abrir el **Monitor Serie**: **115200** y **"Nueva línea"**. Aparece el menú.

## 2. Calibrar (una sola vez; queda guardado aunque se apague)
1. Escribir `u` y Enter.
2. Poner los **dos sensores sobre blanco**, escribir `s` y Enter.
3. Poner el carro **centrado sobre la cinta** (los dos sensores encima), escribir `s` y Enter.
4. Comprobar con `v`: centrado deben dar cerca de **1 y 1**; corrido a un lado, uno baja a 0;
   fuera de la cinta, los dos en 0 y dice "CINTA PERDIDA". `v` otra vez para dejar de ver.
   Si la cinta a la IZQUIERDA da error **negativo**, los cables de los sensores están cruzados.

## 3. Correr
- Poner el carro sobre la cinta, apuntando hacia donde debe avanzar.
- Escribir `i` (o apretar el botón **BOOT** de la placa): arranca a los **2 segundos**. El LED azul queda encendido.
- Para pararlo: `p` o **BOOT** otra vez. También se para solo si pasa 5 s sin ver la cinta o a los 3 minutos.
- Al parar, imprime el tiempo, el % del tiempo en reversa y cuántas maniobras hizo.

Con el botón BOOT se puede probar **sin la computadora**, si el ESP32 tiene corriente de la batería del carro.
Si se alimenta solo por el USB, el cable tiene que alcanzar: llevar la laptop detrás del carro.

## 4. Comparar y anotar
- `c` cambia entre **PREDICTIVO** y la **REGLA** simple, para comparar en la misma pista.
- `+` / `-` cambian la velocidad (PWM de 10 en 10; empieza en 120, con 80 no avanza).
- `l` activa el **registro paso a paso** (tiempo, sensores, acción, modo). Al terminar, copiar todo lo del
  Monitor Serie a un archivo de texto y pasárselo a Claude para ver dónde falla.

Para cada pista anotar: ¿la completó?, tiempo, % en reversa, y si se salió, en qué parte (esquina de 45°,
de 90°, curva, recta...). Una foto de la pista ayuda mucho.

## Qué esperar
- En las esquinas va a hacer **maniobras adelante y atrás**: es normal con 14° de giro. En el simulador
  pasa ~40 % del tiempo en reversa en una pista como la de la foto.
- Si en una esquina retrocede hacia el lado equivocado y no encuentra la cinta, a los pocos pasos cambia de lado solo.
- Si gira al revés: cambiar `DIRECCION_INVERTIDA` a `true` en `carrito_solo.ino`. Si avanza al revés: `TRACCION_INVERTIDA`.

## CAUSA de los reinicios (diagnóstico del 29/11/2026, carro levantado)
| Etapa (orden) | Resultado |
| --- | --- |
| `d0` quieto, motores apagados | sin reinicios (1,5 min) |
| `d1` solo dirección, golpe 100 % | **se reinicia a ~1,3 s** |
| `d2` solo tracción (con impulso) | sin reinicios |
| `d3` todo junto, golpe 100 % | **se reinicia a ~11 s** |
| `d1` con golpe 80 % / 65 % / 50 % | se reinicia / sin reinicios / sin reinicios |
| `d3` con golpe 65 % | sin reinicios (2 vueltas) |

**Es el motor de dirección**: el golpe al 100 % para llegar al tope jala tanta corriente (o mete tanto ruido)
que el ESP32 se apaga. Ahora el golpe es de **65 %** (`g65`) y el sostén `f60`. Comprobar con `t` que las
ruedas igual llegan al tope; si no llegan, probar `g70`, pero no más de 75.

Para poder volver a usar más fuerza en la dirección (arreglo eléctrico):
- capacitor cerámico de 100 nF soldado entre los dos terminales del motor de dirección;
- capacitor electrolítico de 470 a 1000 µF entre VM y GND del TB6612, lo más cerca posible;
- que el ESP32 no se alimente del mismo regulador que los motores (por USB o un regulador aparte);
- cables del motor cortos y trenzados, lejos de los cables del ESP32.

Además, si se reinicia en plena corrida, ahora **sigue solo** en 0,3 s (orden `z` para desactivarlo).
`d`, `d0`...`d3` corren el diagnóstico (ver `diagnostico_reinicios.py`).

## Si el ESP32 se reinicia (el carro "se detiene y no hace nada más")
En el Monitor Serie aparece `ets Jul 29 2019 ... rst:0x1 (POWERON_RESET)` y el menú otra vez, o el aviso
`!!! El ESP32 se REINICIO EN PLENA CORRIDA`. Es una **caída de voltaje** cuando los motores jalan corriente
(sobre todo el de dirección trabado contra el tope, o la tracción cambiando de adelante a atrás).

Qué revisar, en orden:
1. **Batería cargada.** Con la batería baja pasa mucho más (y con PWM 80 el carro ni avanzaba).
2. **Cómo se alimenta el ESP32.** Lo ideal: motores (VM del TB6612) en la batería, y el ESP32 por su USB
   (laptop o power bank) o por un regulador aparte. Si el ESP32 y los motores comparten la misma batería y
   el mismo regulador, cada arranque de motor le baja el voltaje.
3. **Un capacitor grande** (470 a 1000 µF, 16 V o más) entre VM y GND del TB6612, lo más cerca posible,
   y otro entre 5V/VIN y GND del ESP32. Cuidado con la polaridad (la raya del capacitor va a GND).
4. **Tierras firmes:** el GND de la batería, del TB6612 y del ESP32 unidos con buenos cables.
5. **Menos fuerza en la dirección:** el programa empuja al 100 % solo 0,15 s y luego sostiene con
   `f80` (80 %). Si se sigue reiniciando, probar `f70` o `f60`. Si con menos fuerza las ruedas ya no llegan
   al tope, subirlo otra vez.

## Ajustes desde el Monitor Serie (quedan guardados)
El conductor viene **optimizado** (29/11/2026): se probaron ~150.000 pistas simuladas con la física sorteada
según los registros del carro real. En 600 pistas de validación completa 92 % (antes 78 %) y es ~30 % más
rápido. Detalles en `pruebas_optimizacion/RESUMEN.md`.
Segunda ronda (29/11/2026, ~210.000 pistas, física ajustada a los últimos registros: giro derecho más débil,
más inercia): mismo 90 % de completadas que el anterior pero ~8 % más rápido. Detalles en
`pruebas_optimizacion_potente/RESUMEN.md`. Al cargar esta versión se borran los ajustes viejos
de la maniobra (w, r, e, b, a) para usar los optimizados; la calibración, los sensores, la dirección y la
fuerza se conservan.

| Orden | Qué ajusta | Valor optimizado |
| --- | --- | --- |
| `f80` | fuerza con que sostiene el giro (30 a 100 %) | (la que ya tenían) |
| `w20` | pasos de reversa sin ver la cinta antes de cambiar de lado (0 = nunca) | 20 |
| `r38` | pasos máximos de reversa sin ver la cinta | 38 |
| `e3` | idas y vueltas sin avanzar antes de la maniobra decidida (0 = nunca) | 3 |
| `b6` / `a4` | pasos de reversa / de avance al tope de la maniobra decidida | 6 / 4 |
| `k200` | PWM del **impulso** al arrancar o cambiar de sentido (0 = arranque suave) | 200 |
| `j80` | duración del impulso, ms | 80 |
| `q12` | sensibilidad de la **detección de trabado** (0 = no detectar) | 12 |
| `+` / `-` | PWM de la tracción (ahora **queda guardado**) | 140 |
| `h20` | PWM **extra** mientras las ruedas están giradas (adelante y atrás) | 20 |
| `n0` | fuerza al sostener el giro a la **DERECHA** (0 = la misma que `f`) | 0 |

- **Impulso:** al arrancar o cambiar de adelante a atrás, empuja con `k` durante `j` ms y luego baja a la
  velocidad normal. Si con el impulso el ESP32 se reinicia, bajar `k` (por ejemplo `k160`) o usar `k0`.
- **Trabado:** si se le manda moverse en el mismo sentido 0,4 s y las lecturas casi no cambian, le da otro
  impulso (en el registro aparece `# TRABADO`). Si da muchas falsas alarmas, bajar `q` (por ejemplo `q6`);
  si no lo detecta, subirlo (`q20`).
- `m` muestra todos los valores actuales.

### Cambios por los registros del 29/11/2026 (5 corridas, la mejor con PWM 140)
- **Se trababa en las curvas** (lecturas fijas 2-3 s con las ruedas al tope y PWM 120): ahora el PWM base
  es 140 y se guarda, con las ruedas giradas suma `h20` (160), y si se vuelve a trabar enseguida el
  impulso es más fuerte y más largo (en el registro sale `# TRABADO otra vez: impulso FUERTE`).
- **Giraba hacia el lado equivocado después de "cambiar de lado"**: en una corrida, tras retroceder sin ver
  la cinta, cambió de lado a la izquierda y luego, aunque la cinta aparecía a la DERECHA, siguió girando a
  la izquierda 6 veces (~5 s). Ahora, si el lado salió de ese cambio a ciegas, le cree a la cinta en cuanto
  la ve. En el simulador no cambia nada (88,7 % vs 88,4 % en 1600 pistas): es un caso raro, pero real.
- **Las idas y vueltas en la curva larga a la derecha son la maniobra correcta**: el carro gira menos que
  la curva, así que la única forma de pasarla es en "3 puntos" (adelante al tope, atrás con la nariz hacia
  la curva). Se probó sostener el giro cuando la cinta se va por el borde y saltarse la búsqueda adelante:
  en el simulador los dos EMPEORAN (89 % -> 81-86 %), porque el avance al tope también gira el carro.
- Lo que sí puede ayudar con la curva derecha es **más giro físico a la derecha**: probar `o2` (círculo a
  la derecha) con `n0` y después con `n75`; si con `n75` el círculo es más chico, dejarlo. Antes de correr
  con más fuerza, hacer `d1` con el carro levantado para ver que no se reinicie.
