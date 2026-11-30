/*
 * MEDIR EL CARRO: velocidad (adelante y reversa) y tiempo del motor de dirección
 * ------------------------------------------------------------------------------
 * No necesita la Raspberry Pi: solo el ESP32 conectado a la compu con el Monitor Serie
 * del Arduino IDE (115200 baudios, "Nueva línea"). Mismos pines del proyecto (TB6612).
 *
 * ÓRDENES (escribir la letra y Enter):
 *   a = adelante 2 s        A = adelante 4 s
 *   r = reversa 2 s         R = reversa 4 s
 *   i = dirección a la IZQUIERDA 1 s y soltar   (el LED azul marca los momentos)
 *   d = dirección a la DERECHA 1 s y soltar
 *   v = vuelta: adelante con ruedas a la izquierda 10 s (para comprobar el radio de giro)
 *   + / - = subir / bajar el PWM de tracción de 10 en 10 (empieza en 120)
 *   p = parar
 *
 * VELOCIDAD:  v = (distancia con A  -  distancia con a) / 2 s
 *   Restar las dos corridas quita el efecto de arrancar y frenar.
 *
 * DIRECCIÓN: grabar las ruedas delanteras en cámara lenta. El LED se ENCIENDE
 *   cuando se manda girar y se APAGA cuando se suelta. Contar cuadros:
 *   tiempo al tope   = cuadros desde que se enciende el LED hasta que las ruedas paran / fps
 *   tiempo al centro = cuadros desde que se apaga el LED hasta que las ruedas quedan rectas / fps
 */

const int PWMA = 4,  AIN1 = 16, AIN2 = 17;   // tracción
const int PWMB = 23, BIN1 = 18, BIN2 = 19;   // dirección
const int STBY = 13;
const int LED  = 2;                          // LED azul de la placa ESP32 DevKit

int velocidad = 120;                         // PWM de tracción (0..255); con 80 no avanza

void traccion(int dir) {
  if (dir > 0)      { digitalWrite(AIN1, HIGH); digitalWrite(AIN2, LOW);  analogWrite(PWMA, velocidad); }
  else if (dir < 0) { digitalWrite(AIN1, LOW);  digitalWrite(AIN2, HIGH); analogWrite(PWMA, velocidad); }
  else              { digitalWrite(AIN1, HIGH); digitalWrite(AIN2, HIGH); analogWrite(PWMA, 255); }  // freno
}

void direccion(int giro) {
  if (giro > 0)      { digitalWrite(BIN1, HIGH); digitalWrite(BIN2, LOW);  analogWrite(PWMB, 255); }
  else if (giro < 0) { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, HIGH); analogWrite(PWMB, 255); }
  else               { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, LOW);  analogWrite(PWMB, 255); }  // soltar
}

void parar() { traccion(0); direccion(0); digitalWrite(LED, LOW); }

void avanzar(int dir, unsigned long ms) {
  Serial.printf(">> %s %lu s con PWM %d. Marca dónde está el eje trasero AHORA.\n",
                dir > 0 ? "ADELANTE" : "REVERSA", ms / 1000, velocidad);
  delay(1500);                     // tiempo para quitar la mano
  direccion(0);
  traccion(dir);
  delay(ms);
  traccion(0);
  Serial.println(">> listo. Mide cuántos cm avanzó el eje trasero y anótalo.");
}

void girar(int giro) {
  Serial.printf(">> dirección a la %s: LED encendido = motor empujando\n", giro > 0 ? "IZQUIERDA" : "DERECHA");
  delay(1000);
  digitalWrite(LED, HIGH); direccion(giro);
  delay(1000);
  digitalWrite(LED, LOW);  direccion(0);     // soltar: el resorte regresa las ruedas
  delay(1000);
  Serial.println(">> listo. Cuenta los cuadros del video.");
}

void menu() {
  Serial.println();
  Serial.println("=== MEDIR EL CARRO ===");
  Serial.println(" a/A = adelante 2 s / 4 s     r/R = reversa 2 s / 4 s");
  Serial.println(" i/d = dirección izq/der 1 s  v = vuelta con ruedas al tope 10 s");
  Serial.println(" +/- = cambiar PWM            p = parar");
  Serial.printf (" PWM actual: %d\n", velocidad);
}

void setup() {
  Serial.begin(115200);
  pinMode(AIN1, OUTPUT); pinMode(AIN2, OUTPUT); pinMode(PWMA, OUTPUT);
  pinMode(BIN1, OUTPUT); pinMode(BIN2, OUTPUT); pinMode(PWMB, OUTPUT);
  pinMode(STBY, OUTPUT); pinMode(LED, OUTPUT);
  digitalWrite(STBY, HIGH);
  parar();
  menu();
}

void loop() {
  if (!Serial.available()) return;
  char c = Serial.read();
  switch (c) {
    case 'a': avanzar(1, 2000); break;
    case 'A': avanzar(1, 4000); break;
    case 'r': avanzar(-1, 2000); break;
    case 'R': avanzar(-1, 4000); break;
    case 'i': girar(1); break;
    case 'd': girar(-1); break;
    case 'v':
      Serial.println(">> vuelta: adelante con ruedas a la izquierda 10 s. Mide el diámetro del círculo.");
      delay(1500); direccion(1); traccion(1); delay(10000); parar();
      Serial.println(">> listo.");
      break;
    case '+': velocidad = min(255, velocidad + 10); Serial.printf(">> PWM %d\n", velocidad); break;
    case '-': velocidad = max(0, velocidad - 10);   Serial.printf(">> PWM %d\n", velocidad); break;
    case 'p': parar(); Serial.println(">> parado"); break;
    case 'm': menu(); break;
    default: break;   // Enter, espacios
  }
}
