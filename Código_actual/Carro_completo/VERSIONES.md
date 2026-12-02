# Versiones y funcionalidades del carrito

> **Regla de trabajo:** trabajar SIEMPRE sobre la última versión de `main` (`git pull`
> antes de empezar; nunca copiar archivos viejos encima). Antes de cada commit/push, y antes de subir a la Pi:
>
> ```powershell
> py verificar_funciones.py
> ```
>
> Tiene que terminar en **TODO OK**. Si una funcionalidad de esta tabla se pierde, la prueba falla: no se publica.
> Si se cambia una funcionalidad a propósito (con permiso de la usuaria), se actualizan esta tabla y
> `verificar_funciones.py` en el MISMO commit, y se agrega una fila al historial.

## ⭐ Versión de la entrega final

Es el código que corre en el carro para la entrega final. Parte de la versión estable y le agrega:

- **Bifurcación a la derecha con reversa corta** (`bifurcacion_decidida.PARAMETROS_REVERSA_CORTA`): ~13 cm de reversa con
  la nariz hacia la derecha (tope de 18 pasos desde el amarillo), avanza a la derecha hasta tocar la línea y sigue la
  línea normal. Umbral de la V 0,25, para que vea la cinta aunque cambie la luz.
- **Cambiar velocidad dura 3 s** y vuelve sola a la velocidad 1 (`config_colores.CAMBIO_VELOCIDAD_SEG`).
- **Velocidad 2 evidente** (`pi_conducir.V2_TODO_AVANCE`): mientras dura, todo avance (recto o girando) va al PWM de
  `v2`. La Pi sube temporalmente el ajuste `v1` del ESP32 al valor de `v2` y lo devuelve al terminar. Si una corrida
  se corta, se restaura al empezar la siguiente.
- **La reversa de 3 s termina con la cinta centrada** (`retroceso_camino.FIN_CENTRADA`): si al terminar no la ve
  centrada, avanza hacia donde la vio hasta centrarla (máx. 20 pasos). Sirve para cualquier color con "retroceder".
- **Interfaz:** número de corrida y aviso grande "VELOCIDAD 2".

Ajustes del ESP32 con los que se probó: v1 100, v2 175, vr 100, rl 100, ip 170, im 60. **Antes de usarlo en un lugar
nuevo, calibrar la cinta y los colores con la luz de ese lugar.**

## Versión estable (la anterior)

Es la última versión probada en la pista: hace el circuito completo, cuenta los colores y elige la rama pedida en la
bifurcación. Si el carro se queda pegado, revisar primero las pilas AA de los motores (por debajo de ~6 V les falta fuerza).
Contenido: conductor **D2**, bifurcación con maniobra forzada **K** (`acercar_cm` 0, `comprometido` 1), verde con **3 s de
reversa seguidos** (`VERDE_MODO = "camino"`) y protección contra bloqueos (F2h), regla de colores con protección de
10 cm / 8 s, detector de PEGADO con la calibración, reloj monótono, reinicio del ESP32 y PWM 110.

## Funcionalidades que NO se pueden perder

| # | Funcionalidad | Dónde | Por qué / pedido | Desde |
| --- | --- | --- | --- | --- |
| F1 | **Regla de colores**: un color se cuenta SIEMPRE (adelante, en reversa, perdido, en maniobra) y el **mismo color no se vuelve a contar hasta contar otro distinto** | `pi_conducir.ContadorColores` | Pedido explícito de la usuaria (no cambiarla) | 30/11 |
| F1d | El color se decide por **marca completa** (el más leído): el borde rojo de la marca amarilla no cuenta como rojo | `ContadorColores` (`MARCA_*`) | Bucle de preguntas de rama (corrida 08:54) | 01/12 |
| F1e | Un color **distinto** solo cuenta si el carro avanzó ≥ 10 cm netos desde la marca anterior (solo en los 8 s siguientes) | `COLOR_DIST_MIN`, `COLOR_DIST_PASOS` | Verde falso junto a la V → el amarillo volvía a contar (corrida #8) | 01/12 |
| F2 | **Verde**: retrocede 3 s siguiendo la cinta, con la reversa lenta (`rl = 100`) | `RetrocesoVerde`, `config_colores.RETROCEDER_SEG = 3.0` | Requisito del proyecto | 30/11 |
| F2c | v15: la reversa del verde son **3 s SEGUIDOS deshaciendo el camino** por donde vino (`VERDE_MODO = "camino"`, `retroceso_camino.RetrocesoCamino`); el modo anterior (`"retroceso"`: vuelve al último negro si pasa la cinta) sigue disponible | `pi_conducir.VERDE_MODO`, `RetrocesoCamino`, `RetrocesoVerde` | "Que vuelva al último lugar negro" (corrida 10:33) | 01/12 |
| F3 | Conductor **D2** (v13: el J27 desactivado a pedido, queda en `VARIANTES["predictivo J27"]`), **tope de reversa 15**, `inercia = 0` en la Pi, pausa de giro `ESPERA_GIRO = 2` | `conductor_predictivo.VARIANTES["predictivo"]`, `config_carro` | "Tiene que haber un límite en esa reversa"; "primero las ruedas y después el movimiento" | 01/12 |
| F4 | **V v2 afinada** con la geometría MEDIDA (`acercar_cm = 0`): al contar el amarillo los sensores ya están dentro de la V. **V forzada K** (v18 = v16: el límite literal `PARAMETROS_K_FRENO` de la v17 quedó sin activar a pedido de la usuaria) | `bifurcacion_decidida.PARAMETROS` | Derecha 3 % con la v3 → 90,6 % (v9) → 96 % (v10) en el simulador | 01/12 |
| F2i | Cambiar velocidad dura 3 s y vuelve sola a la 1 | `config_colores.CAMBIO_VELOCIDAD_SEG` | Pedido | — |
| F2j | La reversa de 3 s termina con la cinta centrada | `retroceso_camino.FIN_CENTRADA` | Se perdía al terminar la reversa en una diagonal | — |
| F4d | Bifurcación a la derecha con reversa corta y umbral 0,25 | `bifurcacion_decidida.PARAMETROS_REVERSA_CORTA` | Pedido; la luz del día dejaba la cinta bajo el umbral | — |
| F5a | Si el ESP32 deja de mandar lecturas: **pulso de reinicio** y espera 1 s antes de parar | `pi_hardware.ESP.reiniciar_esp`, `ESPERA_REINICIO_SEG` | El ESP32 se quedó colgado (corrida 08:44) | 01/12 |
| F5i | Los tiempos se miden con **`time.monotonic()`** (no saltan si la Pi sincroniza la hora por internet) | `pi_conducir`, `pi_hardware`, `interfaz_carro` | La corrida #11 se paró por un "12 s sin línea" falso: el reloj saltó 33 min | 01/12 |
| F5b | Sin límite de tiempo (se para con Detener); para tras **12 s** sin línea | `config_carro` | Pedido | 30/11 |
| F2h | Si se **pega durante la reversa del verde**: el empujón se ejecuta (va antes que la reversa lenta), el resto de la reversa sigue a la velocidad normal (`retro_rapida`) y la acción tiene un seguro de tiempo (`RETRO_TOPE_SEG`) | `pi_conducir` | Corrida #26: el motor se trabó con `rl` = 100 y quedó en bloqueo infinito | 01/12 |
| F5d | Detector de **PEGADO** + empujón al otro sentido; desde la versión estable decide "a medias sobre la cinta" con la **calibración** (`PEGADO_MEDIAS`), no con números fijos | `PEGADO_*`, `EMPUJE_PASOS` | El motor se quedaba pegado; corrida #32: avisos falsos en rectas | 30/11, 01/12 |
| F5e | Velocidad 2 (rojo) **solo en rectas** | `V2_PASOS`, `V2_ERROR` | Se pasaba de las curvas | 30/11 |
| F6 | **PWM 110** avance y reversa (con 100 se pega en la pista), impulso 170/60 ms, `rl = 100` | ajustes del ESP32 (NVS) | Pedido de la usuaria | 30/11-01/12 |
| F7 | Firmware: clasificador de color por mezcla (rojo vs amarillo); **flashear solo la app en 0x10000** | `esp32/carrito_esp32` | El borde del rojo se leía amarillo; flashear el merged borró la NVS | 30/11 |

Lo que NO hay que reintentar (empeora en el simulador): `ciclo_seguir > 3`, `deshacer = 1`, topes de reversa < 15,
`margen_reversa`, `volver = 1` en la V, la V v3 con `acercar_cm` > 0 (geometría real), PWM 100 en avance.

## Historial de versiones

| Versión | Fecha y hora | Quién | Qué cambió | Commit / dónde |
| --- | --- | --- | --- | --- |
| v1 | 30/11 noche | laptop | Conductor "ronda4", pausa de giro, regla de colores, reversa del verde con pulsos | (antes del repo) |
| v2 | 01/12 ~08:00 | laptop | Conductor del entrenamiento realista nocturno (F1, ESPERA_GIRO 2, BUSQUEDA_PI 5) | (antes del repo) |
| v3 | 01/12 ~09:00 | laptop | Reinicio del ESP32 (F5a), colores por marca completa (F1d) | primer commit |
| v4 | 01/12 ~10:10 | laptop | Tope de reversa 15 | primer commit |
| v5 | 01/12 ~11:00 | laptop | Verde vuelve al último negro (F2c), V v3 (después revertida) | `928f97f` |
| v6 | 01/12 ~12:40 | desktop | Conductor D2 (GPU), V v3 afinada | `76e8bf5` |
| v7 | 01/12 ~13:40-14:10 | laptop | V: `atras_extra_der` (rama derecha) | `6559093`, `45e3c8f` |
| v8 | 01/12 ~14:40 | laptop | V medida: vuelve la v2 (`acercar_cm = 0`) | commit "V: vuelve la v2" |
| v9 | 01/12 ~15:20 | laptop | V v2 afinada (#21: der 90,6 %), protección de color 10 cm / 8 s (F1e), `verificar_funciones.py` y esta tabla | `c1ea8b7` |
| v10 | 01/12 ~15:45 | desktop | V medida en el simulador (V de 84°, tronco recto 0,33 m) y búsqueda grande de la V en la GPU: `buscar_atras_der` 2, `atras_extra_der` 2, `busca_atras` 17 (der 92 → 96 %, izq 98 → 99 %). La v9 queda en `PARAMETROS_V9` | `d74e715` |
| v11 | 01/12 ~16:00 | laptop | Reloj monótono (F5i): arregla el paro falso de la corrida #11. La V sigue en v10 | `c976f7c` |
| v12 | 01/12 ~17:20 | desktop + laptop | Simulador recalibrado con las corridas #10-#12 (desktop) y conductor J27 ACTIVO para la prueba A/B (atascos −14 a −22 % en el simulador; zigzag +7-10 %). El D2 queda en `"predictivo D2"` | v12 |
| v13 | 01/12 ~17:50 | laptop | J27 desactivado a pedido de la usuaria: vuelve el D2. Tareas al desktop: forzar la curva en la V y verde con 3 s de reversa seguidos | `f105504` |
| v14 | 01/12 ~18:55 | desktop + laptop | V forzada K activa (desktop: llegada torcida reproducida en el simulador; derecha torcida 82 -> 91 %). La v10 en `PARAMETROS_V10` | `52c9e8a` |
| v15 | 01/12 ~19:20 | desktop + laptop | Verde: 3 s de reversa SEGUIDOS deshaciendo el camino (`VERDE_MODO = "camino"`, desktop), activado a pedido de la usuaria | `d760cc0` |
| v16 | 01/12 ~20:45 | laptop | Arreglo del bloqueo de la corrida #26 (se pegó en la reversa lenta del verde y el empujón nunca se ejecutaba): F2h | `8966a89` |
| v17 | 01/12 ~21:30 | desktop + laptop | Prueba elegida por la usuaria: V con límite literal de reversa (`PARAMETROS_K_FRENO`) y `deriv_reset=1` en el conductor (arregla el giro a la izquierda de la V1 de la #23). En el simulador el límite sale peor: decide la pista | `75b87b6` |
| v18 | 01/12 ~21:45 | laptop | La usuaria pidió volver a la versión anterior: V = K (sin el límite literal) y conductor D2 sin `deriv_reset` (= v16) | v18 |
| Versión estable | — | laptop | **Detector de PEGADO con la calibración: quita los frenazos falsos en rectas (corrida #32) y sigue detectando los pegues reales (#26)** | este commit |
| **Versión de la entrega final ⭐** | — | — | Bifurcación a la derecha con reversa corta, cambiar velocidad de 3 s con velocidad 2 en todo avance, reversa que termina con la cinta centrada, aviso de velocidad en la interfaz | este commit |
