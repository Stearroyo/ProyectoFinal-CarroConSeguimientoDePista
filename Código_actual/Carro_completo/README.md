# Carrito seguidor de línea (Raspberry Pi 5 + ESP32)

> **Versión de la entrega final: el último código probado en la pista.**
> Sigue la pista completa, cuenta los colores (rojo, verde, azul; amarillo = bifurcación) y elige la rama pedida.
> Qué hace y qué no se puede perder: ver **`VERSIONES.md`** (tabla de funcionalidades e historial). Antes de cambiar algo,
> correr `py verificar_funciones.py` (tiene que decir `TODO OK`). Configuración del ESP32 usada: avance PWM 100, reversa PWM 100,
> velocidad 2 PWM 175, reversa lenta PWM 100, impulso de arranque 170 durante 60 ms. Calibrar cinta y colores en el lugar. Con pilas AA de los motores por
> debajo de ~6 V el carro se queda pegado: cambiar las pilas.

Software del carro: firmware del ESP32, programas e interfaz de la Raspberry Pi, y un simulador
en la PC para probar y entrenar. Ajustado a las medidas del carro del proyecto:

| Medida | Valor | |
| --- | --- | --- |
| Distancia entre ejes | 19 cm | medida |
| Ángulo máximo de ruedas | 14,3° (radio de giro de 75 cm al centro del carro) | medida; a la derecha a veces gira menos |
| Sensores de línea | 30 cm delante del eje trasero, 1,5 cm entre ellos | medida |
| Cinta | 1,8 cm de ancho; centrado, los dos sensores quedan encima | medida |
| Velocidad | 0,38 m/s adelante y 0,22 m/s en reversa, con PWM 120 (con 80 no avanza) | medida |
| Motor de dirección | casi instantáneo (0,10 s al tope) | medida aproximada |

**Conductor recomendado: `predictivo`** (`conductor_predictivo.py`). Recuerda de qué lado perdió la cinta y
sostiene el giro hacia ese lado. En el simulador, con estas medidas, completa la pista tipo la real en ~40 s
(la regla simple tarda ~90 s y completa menos). Detalles y formas de fallar en `pruebas_predictivo/REPORTE.md`.

## Archivos

| Archivo | Dónde corre | Para qué |
| --- | --- | --- |
| `interfaz_carro.py` | Pi | **La interfaz del proyecto** (tkinter): iniciar/detener, color → acción, ruta en la bifurcación, preguntas, conteos. |
| `pi_conducir.py` | Pi | El ciclo que maneja el carro (lo usa la interfaz; también se puede correr desde la terminal). |
| `conductor_predictivo.py` | Pi y PC | El conductor recomendado. |
| `bifurcacion_v2.py` | Pi y PC | Otra maniobra de bifurcación, mejor si las ruedas giran 22° o más. |
| `config_carro.py` | Pi y PC | **Todas las medidas.** |
| `config_colores.py` | Pi | Qué hace el carro con cada color (la interfaz guarda lo elegido en `colores_guardados.json`). |
| `comun.py` | Pi y PC | Acciones, estado, regla, tabla y la maniobra de bifurcación. |
| `interfaz.py` | Pi | Pregunta por terminal (cuando se usa `pi_conducir.py` sin la interfaz gráfica). |
| `pi_hardware.py` | Pi | Serial con el ESP, calibración, motores. Trae un ESP simulado para probar en la PC. |
| `pi_leer_sensores.py` | Pi | Ver las lecturas de los sensores en vivo. |
| `pi_calibrar.py` | Pi | Calibrar los sensores de línea (crea `calibracion.json`). |
| `pi_calibrar_color.py` | Pi | Calibrar el sensor de color: negro, blanco, rojo, verde, azul y amarillo (queda guardado en el ESP32). También con el botón **Calibrar colores** de la interfaz. `probar` muestra qué color ve. |
| `pi_probar_acciones.py` | Pi | Probar cada acción del carro. |
| `esp32/carrito_esp32/carrito_esp32.ino` | ESP32 | Lee los TCRT5000 y el sensor de color (20/s), los manda por USB y maneja el TB6612. |
| `esp32/medir_carro/medir_carro.ino` | ESP32 | Mide velocidad y motor de dirección (ver `MEDICIONES.md`). |
| `simulador.py`, `entrenar.py`, `visual.py` | PC | Simulador, entrenamiento de la tabla Q, dibujos y animaciones. |
| `calcular_medidas.py` | PC | Pasa las mediciones a `config_carro.py`. |
| `probar_predictivo.py`, `pruebas_predictivo/` | PC | Pruebas del conductor predictivo y su reporte. |

## Conexiones (las mismas del repositorio del proyecto)

```
 TCRT5000 izquierdo (colector) ── GPIO32 ┐
 TCRT5000 derecho   (colector) ── GPIO35 │
 TCS3200  S0 25  S1 26  S2 27  S3 33  OUT 34
 TB6612  PWMA 4  AIN1 16  AIN2 17        │ ESP32-WROOM-32 ──USB── Raspberry Pi 5
         PWMB 23 BIN1 18  BIN2 19        │
         STBY 13                         ┘
 motor A = tracción trasera, motor B = dirección (DC con resorte)
```

- **La Pi y el ESP se hablan por el cable USB** (115200 baudios), no por I2C. El ESP32 se conecta a un puerto
  USB de la Raspberry Pi con el mismo cable con que se programa.
- Los TCRT5000 van alimentados a 3,3 V como en el README del proyecto, así el pin nunca pasa de 3,3 V.
- Dirección: "izquierda" y "derecha" mandan el motor B al tope; "centro" lo suelta y el resorte lo regresa.
  Si gira al revés, cambia `DIRECCION_INVERTIDA` en el `.ino`; si avanza al revés, `TRACCION_INVERTIDA`.

## Usar el carro desde la Raspberry Pi (con la interfaz)

1. **Cargar el ESP32** (desde la laptop, con Arduino IDE): abrir `esp32/carrito_esp32/carrito_esp32.ino`,
   placa "ESP32 Dev Module", y subirlo. Antes, pegar la calibración de color (ver "Colores" más abajo).
2. **Pasar el paquete a la Raspberry Pi:** el archivo `carrito_raspberry.zip` tiene todo lo necesario.
   Copiarlo a la Pi (memoria USB, Pi Connect, o subiéndolo a GitHub) y descomprimirlo en la carpeta personal:
   ```bash
   cd ~
   unzip carrito_raspberry.zip        # crea la carpeta ~/carrito
   cd ~/carrito
   ```
3. **Instalar** (una sola vez; instala las librerías, da permiso al USB y crea el ícono de la interfaz):
   ```bash
   bash instalar_pi.sh
   sudo reboot
   ```
4. **Conectar el ESP32 a un USB de la Pi**, revisar que todo esté bien y calibrar los sensores de línea
   (la calibración, una vez o si cambia la luz o la altura de los sensores):
   ```bash
   cd ~/carrito
   python3 verificar_pi.py
   python3 pi_calibrar.py
   python3 pi_calibrar_color.py      # sensor de color sobre cada color de la pista
   ```
   `verificar_pi.py` dice exactamente qué falta: librerías, permisos, si el ESP32 no aparece o tiene
   otro programa cargado, o si falta calibrar.
5. **Abrir la interfaz** en el escritorio de la Pi (o por Pi Connect, igual que antes por Wi-Fi):
   con el ícono "Carrito seguidor de pista" (menú Educación o escritorio), o con
   ```bash
   cd ~/carrito
   python3 interfaz_carro.py
   ```
   - Elegir el conductor (`predictivo`), la acción de cada color y la ruta en la bifurcación, y presionar **INICIAR**.
   - Si un color tiene "Preguntar", el carro frena y aparece una ventana: Seguir, Ruta izquierda/derecha,
     Parar, Frenar un rato, Retroceder o Cambiar velocidad.
   - "Tomar ahora" toma una ruta en el momento. **DETENER** para el carro.
   - Para probarla sin carro (en la Pi o en la PC), marcar "Simulador" antes de INICIAR.

## Instalación en la PC (simulador y entrenamiento)

Todos los comandos `py ...` se corren DENTRO de esta carpeta:
```powershell
cd "C:\Users\gabyr\Documents\TEC\2026\II sem 2026\Microprocesadores y microcontroladores\carrito santi"
py -m pip install numpy matplotlib pyserial
```

## Medir velocidad y motor de dirección (sin la Pi)
Ver `MEDICIONES.md`: se sube `esp32/medir_carro/medir_carro.ino` y se usa el Monitor Serie;
`py calcular_medidas.py` pasa los resultados a `config_carro.py`.

## Ver el entrenamiento

```powershell
py entrenar.py entrenar --ver                       # ventana en vivo: último recorrido + curva de aprendizaje
py entrenar.py entrenar --ver --ver-cada 5          # se actualiza más seguido (entrena un poco más lento)
py entrenar.py animar --pista foto --semilla 3      # animación del carro manejando con la tabla
py entrenar.py animar --pista foto --zoom           # la cámara sigue al carro de cerca
py entrenar.py animar --conductor regla --pista foto --gif regla.gif   # guardarla como GIF
py entrenar.py ver --pista foto --semilla 3         # el recorrido completo en un PNG
```
- En la ventana en vivo: a la izquierda la última pista entrenada (azul = adelante, rojo = reversa);
  a la derecha el % de pistas completadas (verde) y cuánto está explorando al azar (gris).
- En la animación, los sensores se ven **negros cuando están sobre la cinta** y blancos sobre el piso,
  y arriba a la izquierda aparecen la acción elegida, las lecturas y si está eligiendo rama.
- Al terminar cada entrenamiento se guarda la curva en `q_tabla_curva.png`.

## Tipos de pista

`--pista` elige con qué pistas se entrena, evalúa o dibuja (por defecto `TIPO_PISTA` de `config_carro.py`):

| Pista | Qué tiene |
| --- | --- |
| `curvas` | Arcos de 60° a 180° con radio de 12 a 50 cm (la pista del plan original). |
| `esquinas` | 8 esquinas cerradas de **45° y 90°** (±5°, punta o radio de hasta 2 cm) unidas por rectas de solo 8 a 30 cm: zigzags, U angostas, escaleras. |
| `foto` | Como la pista real: vuelta tipo octágono con lados de 30 a 80 cm, esquinas de 45° (a veces 90°) y al menos una **bifurcación en V de 45°** que se vuelve a unir. |
| `mixta` | Cada tramo es al azar una curva, una esquina o una bifurcación. |

Los parámetros están en `config_carro.py` (`ESQUINAS_GRADOS`, `FOTO_*`, `BIF_*`...).

## Bifurcaciones en V

En el proyecto se elige la rama en la interfaz y la cámara avisa cuando llega la V. Aquí:
- Al llegar el aviso, durante `BIF_SEG` (2 s) el carro **sigue el borde de la cinta del lado pedido**
  (para la izquierda: sensor izquierdo afuera y derecho encima). Al abrirse la V, ese borde se va por esa rama.
  Si pierde la línea, decide el conductor normal (regla o tabla).
- En el simulador, el aviso llega 15 cm antes de la V (`BIF_ANTICIPO`), como si fuera la cámara.
- En el carro, mientras corre `pi_conducir.py`, escribe `i` o `d` y Enter (o `b` para la rama de `--rama`).
  Para conectar la cámara, su código solo tiene que llamar a `avisar_bifurcacion(1)` (izquierda) o `(-1)` (derecha).

## Colores (sensor TCS3200)

El ESP32 clasifica el color igual que el código del proyecto (negro, blanco, rojo, verde, azul y
**amarillo**, con el mismo filtro de estabilidad) y cuenta los segmentos. Se lo manda a la Pi en cada
lectura: `S,<ir_izq>,<ir_der>,<color>,<rojos>,<verdes>,<azules>,<amarillos>`.

- **Dónde van las marcas:** el sensor de color está a la **derecha** del carro (unos 5 cm por fuera, casi
  en línea con las llantas) y a ~6 cm del eje trasero, o sea **~24 cm detrás** de los sensores de la cinta.
  Las marcas se pegan a la **derecha de la cinta**, en la línea por donde pasa ese sensor (medirla con el
  carro centrado sobre la cinta), de 10 cm o más de largo y unos 6 cm de ancho, en tramos rectos.
- **AMARILLO = bifurcación.** Va siempre antes de cada V: su inicio, unos **50 cm antes** de donde se
  separan las ramas (al frenar, los sensores de la cinta ya van ~35 cm adelante de la marca). El carro **siempre** frena y pregunta
  qué rama tomar (ventana con IZQUIERDA / DERECHA; en la terminal `i` / `d`). Al responder empieza la
  maniobra: durante `BIF_SEG` (2 s) sigue el borde de la cinta del lado elegido y así entra en esa rama.
  No se configura: los demás colores (rojo, verde, azul) sí.
- **Calibrar el color:** en la interfaz, botón **Calibrar colores** (con el carro detenido): poner el
  SENSOR DE COLOR sobre cada color y "Medir". También `python3 pi_calibrar_color.py`. Queda guardado en
  el ESP32 (orden `K,<0..5>`); "Volver a la tabla de fábrica" la borra.
- **Solo colores:** el ESP32 reconoce ROJO, VERDE, AZUL y AMARILLO comparando solo el TONO (no el
  brillo); el piso blanco y el negro son "nada". Lee el color ~60-100 veces por segundo (segmentos de 5 cm).
  El verde es el más difícil (oscuro y de tono parecido al piso): la marca tiene que tapar todo lo que ve el
  sensor; calibrarlo justo por donde pasa el sensor.
- **Acciones (lo que pide el proyecto):** Frenar = 10 s quieto y sigue. Retroceder = 3 s hacia atrás
  SIGUIENDO la cinta y más lento (ajuste `rl`, PWM 120) y sigue adelante. Cambiar velocidad = alterna 1 / 2;
  la 2 solo con las ruedas rectas. Probado en el simulador con `probar_acciones_color.py`
  (`pruebas_acciones_color/RESUMEN.md`): retroceder recto completa 55 % de las pistas, siguiendo la cinta
  al 70 % de la velocidad 87 % (igual que sin retroceder); el doble de velocidad en todo 57 %, solo en las
  rectas 88 %.
- **Enfriamiento:** después de una acción, el mismo color se ignora unos segundos (amarillo 6 s, verde 8 s,
  rojo y azul 5 s, contados desde que termina la acción) y durante una acción o la maniobra de la
  bifurcación no se hace caso a ningún color. El conteo de segmentos empieza en 0 en cada corrida y solo
  cuenta las marcas que sí disparan una acción.
- **Qué hace con cada color:** se elige en `interfaz_carro.py` (Frenar 10 s, Retroceder 3 s, Cambiar velocidad,
  Tomar ruta o Preguntar). Con "Preguntar", el carro frena y aparece una ventana para decidir.
  Sin la interfaz gráfica, `pi_conducir.py` pregunta en la terminal: Enter = seguir, `p` = parar,
  `i`/`d` = ruta izquierda/derecha, `f` = frenar un rato, `r` = retroceder, `v` = cambiar de velocidad.
- **Dos velocidades:** el ESP acepta `V,1` y `V,2` (PWM 140 y 170; +20 con las ruedas giradas).
- **Probar en la PC:** `py interfaz_carro.py` con "Simulador" marcado, o
  `py pi_conducir.py predictivo --simulado --pista foto --colores-sim` (pone una marca amarilla antes de cada V).
- La Pi y el ESP se hablan por USB, no por I2C (ver "Conexiones").

## Paso a paso

### En la PC
```powershell
py entrenar.py comparar --pista foto                # 'solo adelante' vs 'regla de 3 tiempos'
py entrenar.py entrenar --pista mixta --aleatorio   # entrena la tabla Q (la tabla rinde menos que el predictivo)
py entrenar.py evaluar                              # tabla vs regla en los 4 tipos de pista
py pi_conducir.py tabla --simulado --pista foto --semilla 3   # el programa de la Pi, contra el simulador
```

### Versión del estado
- **Versión 1** (la del plan): nivel del error, tendencia y última acción.
- **Versión 2** (por defecto): igual, pero cuando la línea está perdida la tendencia (que ahí no dice nada)
  se cambia por *cuánto tiempo lleva perdida* (≤4 pasos, ≤12, más). Le da memoria a la tabla para las
  maniobras de varios pasos. Sigue siendo de 126 estados. En las pruebas ganó a la versión 1.

La versión queda guardada en `q_tabla.json`, y la Pi usa automáticamente la misma con la que se entrenó.

### Fase 1 y 4. Motores
Sube el firmware, conecta el USB y en la Pi:
```bash
python3 pi_probar_acciones.py      # escribe 0..5 para cada acción, 't' para todas
```

### Fase 2. Sensores
```bash
python3 pi_leer_sensores.py        # deben llegar ~20 Hz y cambiar al pasar sobre la cinta
```

### Fase 3. Calibrar
```bash
python3 pi_calibrar.py             # blanco, luego barrer de lado a lado -> calibracion.json
python3 pi_leer_sensores.py        # centrado: los dos cerca de 1 y error ~0
python3 pi_calibrar.py barrido     # mide qué tan rápido cae la lectura -> valor de SIG
```
La calibración corrige sola que sobre la cinta el valor sea alto. Si el error sale con el signo al revés
(cinta a la izquierda y error negativo), los sensores izquierdo y derecho están cruzados.

### Fase 5. Medir lo que falta y volver a entrenar
```bash
python3 pi_probar_acciones.py      # 'm 3' mide velocidad (y con la acción 4, la de reversa)
                                   # 'v 10' da vueltas con las ruedas al tope para comprobar el radio
```
Pon `V`, `V_REVERSA`, `SIG` y los tiempos del motor de dirección en `config_carro.py` (en la PC y en la Pi),
compara con `py entrenar.py radio` y vuelve a entrenar.

### Fase 6. Regla de 3 tiempos en el carro (base de comparación)
```bash
python3 pi_conducir.py regla --sin-motores    # primero sin moverse, para ver qué decide
python3 pi_conducir.py regla
```

### Fase 7. Tabla entrenada
Copia `q_tabla.npy` y `q_tabla.json` a la Pi y:
```bash
python3 pi_conducir.py tabla --rama izq
```
Si la tabla se entrenó con medidas distintas a las de `config_carro.py`, el programa avisa.

### Fase 8. Ajustar
- Cada corrida queda en `registros/*.csv` (lecturas, error, estado, acción, bifurcación): ahí se ve dónde falla.
- `--aleatorio` entrena con velocidad, ángulo, distancia entre ejes, caída del sensor y tiempos del motor de
  dirección un poco distintos en cada pista, más ruido y a veces un paso de retraso (márgenes `VAR_*`).
- `--costo-paso 0.1` castiga cada paso, para buscar que termine más rápido.
- `--desde q_tabla.npy` sigue entrenando una tabla existente.

## Seguridad en el carro real
- El ESP **frena** si no recibe una orden en 300 ms (por ejemplo si se cuelga la Pi).
- `pi_conducir.py` para si pasa `PARO_SIN_LINEA_SEG` sin línea, al llegar a `TIEMPO_MAX_SEG`,
  si el ESP deja de mandar lecturas, o con Ctrl+C.
- Usa una velocidad baja (`VELOCIDAD_ADELANTE` en el `.ino`). El simulador supone velocidad constante.
