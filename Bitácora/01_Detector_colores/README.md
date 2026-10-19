**Fecha:** 07/10/2026

## Trabajo realizado
Se desarrolló la demo del detector de colores utilizando el sensor de color TCS3200, que incluye un arreglo de fotodiodos con filtros rojo, verde, azul y sin filtro, junto con 4 LEDs blancos que iluminan la superficie. El sensor convierte la intensidad de luz reflejada en una onda cuadrada cuya frecuencia es proporcional a la intensidad del color seleccionado. Todo el procesamiento de esta señal lo realiza el ESP32-WROOM-32, y únicamente el resultado (el
color detectado) se envia a la Raspberry Pi por I²C.
