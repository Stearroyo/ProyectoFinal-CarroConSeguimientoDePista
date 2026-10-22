# Seguidor de línea - Sensores infrarrojos (TCRT5000)

Código `esp32_paso4_infrarrojos.ino`: es el código del paso 3 (sensor de color + I2C) con los dos sensores infrarrojos agregados. Todavía no controla motores; solo lee los sensores y decide la corrección.

## Funcionamiento

Los dos TCRT5000 van al frente del carro, uno a cada lado de la cinta negra.

- Con el carro centrado, la cinta pasa entre los dos sensores y ambos ven **piso**.
- Si un sensor ve la **cinta**, el carro se corrió hacia el otro lado y debe girar hacia ese sensor.

| IR izquierdo | IR derecho | Corrección |
|---|---|---|
| piso | piso | RECTO |
| cinta | piso | GIRAR IZQ |
| piso | cinta | GIRAR DER |
| cinta | cinta | CRUCE (cruce o bifurcación) |

El resultado queda guardado en la variable `correccion`, para usarse después con los motores. La variable `ultimoLado` guarda el último lado donde se vio la cinta.

## Conexión

Se usan los TCRT5000 sueltos (sin módulo), cada uno con dos resistencias.

| Patita del TCRT5000 | IR izquierdo | IR derecho |
|---|---|---|
| A (ánodo del LED) | resistencia 100 Ω → 3V3 | resistencia 100 Ω → 3V3 |
| K (cátodo del LED) | GND | GND |
| C (colector) | GPIO 32 + resistencia 10 kΩ → 3V3 | GPIO 35 + resistencia 10 kΩ → 3V3 |
| E (emisor) | GND | GND |

- La resistencia de 10 kΩ, el colector y el GPIO van en el mismo punto.
- Se alimentan con 3.3 V para que el pin del ESP32 nunca reciba más de 3.3 V.
- GPIO 32 y 35 son entradas analógicas (ADC1).

## Lectura por rangos

`analogRead()` da un valor de 0 a 4095. Sobre blanco el valor es bajo y sobre la cinta es alto. Cada lectura es el promedio de 4 mediciones.

Cada sensor tiene dos límites:

```
0 ──── piso ──── pisoMax ── zona gris ── cintaMin ──── cinta ──── 4095
```

- Valor ≤ `pisoMax`: piso.
- Valor ≥ `cintaMin`: cinta.
- En medio (zona gris): se mantiene el estado anterior, así no tiembla en el borde de la cinta.

Valores calibrados actuales:

```cpp
int pisoMaxIzq  = 1404;
int cintaMinIzq = 2749;
int pisoMaxDer  = 1111;
int cintaMinDer = 2207;
```

## Comandos del monitor serie (115200)

Además de los comandos del sensor de color (`c`, `t`, `0`, `d`):

| Comando | Qué hace |
|---|---|
| `i` | Muestra / oculta las lecturas de los IR y la corrección |
| `u` | Calibra los IR (blanco y cinta) |

Los IR se leen siempre, con el carro detenido o activo, así que se pueden probar sin la Raspberry.

## Calibración

1. Poner los sensores a su altura final (2 - 5 mm del piso).
2. Escribir `u`.
3. Poner los dos sensores sobre blanco y escribir `s` + Enter.
4. Poner los dos sensores sobre la cinta y escribir `s` + Enter.
5. Copiar los cuatro valores que se imprimen y pegarlos en el código.
6. Volver a subir el código.

El rango se calcula dividiendo la distancia entre blanco y cinta en tres partes: el primer tercio es piso, el del medio es zona gris y el último es cinta. Si un sensor imprime `OJO: este sensor casi no distingue`, revisar altura, alineación, luz ambiente y resistencias.

## Prueba

Escribir `i` y verificar:

| Situación | Debe salir |
|---|---|
| Los dos sobre blanco | `-> RECTO` |
| Cinta bajo el izquierdo | `-> GIRAR IZQ` |
| Cinta bajo el derecho | `-> GIRAR DER` |
| Cinta bajo los dos | `-> CRUCE` |
