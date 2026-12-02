# Mediciones del carro (velocidad y motor de dirección)

Duración: unos 20 minutos. No hace falta la Raspberry Pi.

## Qué se necesita
- El carro con la batería cargada (la velocidad cambia con la carga: medir con batería llena).
- Compu con Arduino IDE y el cable USB del ESP32.
- Cinta métrica o regla, y cinta de pintor para marcar.
- Celular con **cámara lenta** (120 o 240 cuadros por segundo).

## 1. Cargar el programa de medición
1. Abrir en Arduino IDE: `esp32\medir_carro\medir_carro.ino`
2. Herramientas → Placa → **ESP32 Dev Module** (la misma que usan en el proyecto).
3. Herramientas → Puerto → el COM del ESP32.
4. Subir (flecha →). Si se queda en "Connecting...", mantener presionado el botón **BOOT** del ESP32 hasta que empiece a cargar.
5. Abrir el **Monitor Serie** (lupa arriba a la derecha): **115200 baudios** y **"Nueva línea"**.
   Debe aparecer el menú `=== MEDIR EL CARRO ===`.

Las órdenes se escriben en la barra del Monitor Serie y se manda con Enter.
Cada movimiento empieza 1,5 s después del Enter, para que dé tiempo de quitar la mano.
El cable USB tiene que alcanzar: ir caminando detrás del carro con la compu, o usar un cable largo.

## 2. Velocidad (adelante y reversa)
Hacerlo sobre las láminas blancas de la pista, en recta.

1. Poner un pedazo de cinta en el piso justo debajo del **eje trasero** (o de la punta del carro: lo importante es medir siempre desde el mismo punto del carro).
2. Escribir `a` → avanza 2 s y frena. Medir cuántos **cm** avanzó.
3. Regresar el carro a la marca. Escribir `A` → avanza 4 s. Medir los cm.
4. Repetir `a` y `A` **3 veces cada uno**.
5. Lo mismo en reversa con `r` (2 s) y `R` (4 s).
6. Si el carro se desvía mucho, enderezar las ruedas con la mano antes de cada prueba y medir la distancia en línea recta.

| Prueba | Vez 1 (cm) | Vez 2 (cm) | Vez 3 (cm) |
| --- | --- | --- | --- |
| `a` adelante 2 s |  |  |  |
| `A` adelante 4 s |  |  |  |
| `r` reversa 2 s |  |  |  |
| `R` reversa 4 s |  |  |  |

Cuenta: velocidad = (cm con `A` − cm con `a`) ÷ 2 s. Así se cancelan el arranque y el frenado.

## 3. Motor de dirección (cuánto tarda en girar y en volver)
Con el carro en el piso (como va a trabajar) y sin avanzar.

1. Poner el celular **en cámara lenta**, cerca de una rueda delantera, de forma que en la imagen se vea también el **LED azul** de la placa ESP32 (está al lado del LED rojo de encendido).
2. Empezar a grabar y escribir `i`. Pasa esto:
   - se **enciende el LED** y el motor empuja la dirección a la izquierda durante 1 s;
   - se **apaga el LED** y suelta el motor: el resorte regresa la rueda al centro.
3. Repetir con `d` (derecha). Grabar 2 o 3 veces cada una.
4. En el video, avanzar cuadro por cuadro (en el celular, o en la compu con un reproductor como VLC, tecla `E`) y contar:
   - **Al tope**: cuadros desde el primer cuadro con el LED encendido hasta que la rueda deja de moverse.
   - **Al centro**: cuadros desde el primer cuadro con el LED apagado hasta que la rueda queda recta.
5. Anotar también a cuántos cuadros por segundo graba el celular (aparece en los ajustes de cámara lenta).

| Prueba | Cuadros al tope | Cuadros al centro |
| --- | --- | --- |
| `i` vez 1 |  |  |
| `i` vez 2 |  |  |
| `d` vez 1 |  |  |
| `d` vez 2 |  |  |

Cuadros por segundo del video: ______

Si el ESP32 no tiene LED azul, conectar un LED con una resistencia de 220 Ω entre el GPIO 2 y GND.
Si la rueda no regresa sola al centro, apuntarlo: es importante para el simulador.

## 4. Radio de giro (comprobación, opcional)
Necesita espacio libre de 1 m × 1 m. Escribir `v`: da vueltas con las ruedas al tope a la izquierda por 10 s.
Medir el **diámetro** del círculo que hace la rueda trasera (de lado a lado). Con sus medidas debería dar cerca de **66 cm**.

Para parar en cualquier momento: escribir `p` y Enter, o desconectar la batería.

## 5. Pasar los resultados
En PowerShell:
```powershell
cd "C:\Users\gabyr\Documents\TEC\2026\II sem 2026\Microprocesadores y microcontroladores\carrito santi"
py calcular_medidas.py
```
Va preguntando los números (se pueden escribir las 3 repeticiones separadas por espacios: `52 50 53`),
calcula la velocidad y los tiempos, y al final pregunta si los guarda en `config_carro.py`.
Después se vuelve a entrenar, o se ajustan los números en el simulador.

## 6. Al terminar
Volver a cargar el programa del carro: `esp32\carrito_esp32\carrito_esp32.ino` (o el código del proyecto).
