#!/bin/bash
# Instala lo necesario para el carrito en la Raspberry Pi y crea el ícono de la interfaz.
# Uso (dentro de la carpeta del carrito):   bash instalar_pi.sh
set -e
cd "$(dirname "$0")"
CARPETA="$(pwd)"

echo
echo "== 1/3 Instalando librerías (puede pedir la contraseña de la Pi) =="
sudo apt update
sudo apt install -y python3-serial python3-tk python3-numpy

echo
echo "== 2/3 Permiso para usar el puerto USB del ESP32 =="
sudo usermod -aG dialout "$USER"

echo
echo "== 3/3 Ícono de la interfaz (menú y escritorio) =="
ICONO="[Desktop Entry]
Type=Application
Name=Carrito seguidor de pista
Comment=Interfaz del carro (iniciar, colores, bifurcaciones)
Exec=python3 \"$CARPETA/interfaz_carro.py\"
Path=$CARPETA
Icon=applications-games
Terminal=false
Categories=Education;"
mkdir -p "$HOME/.local/share/applications"
echo "$ICONO" > "$HOME/.local/share/applications/carrito.desktop"
ESCRITORIO="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$ESCRITORIO" ]; then
    echo "$ICONO" > "$ESCRITORIO/carrito.desktop"
    chmod +x "$ESCRITORIO/carrito.desktop"
fi
chmod +x verificar_pi.py interfaz_carro.py 2>/dev/null || true

echo
echo "Listo."
echo "  1) REINICIA la Pi para que se aplique el permiso del USB:   sudo reboot"
echo "  2) Conecta el ESP32 (con carrito_esp32.ino cargado) a un USB de la Pi."
echo "  3) En esta carpeta:   python3 verificar_pi.py"
echo "  4) Calibra los sensores una vez:   python3 pi_calibrar.py   y   python3 pi_calibrar_color.py"
echo "  5) Abre la interfaz con el ícono 'Carrito seguidor de pista' (menú Educación o escritorio)"
echo "     o con:   python3 interfaz_carro.py"
