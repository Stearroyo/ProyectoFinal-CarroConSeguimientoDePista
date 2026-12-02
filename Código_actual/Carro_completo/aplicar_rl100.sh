#!/bin/sh
# Pone en el ESP32 la reversa lenta del verde a PWM 100 (rl=100). Abrir el puerto reinicia el ESP32: carro quieto.
sed -i 's/^AJ = .*/AJ = [("rl", 100)]/' ~/aplicar_fuerza.py && python3 ~/aplicar_fuerza.py
