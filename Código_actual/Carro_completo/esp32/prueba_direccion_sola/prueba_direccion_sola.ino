/*
 * PRUEBA SIN COMPUTADORA (30/11/2026): al encenderse, mueve SOLO la dirección
 * (izquierda 1 s, centro 0,5 s, derecha 1 s, centro 0,5 s, y repite). La tracción queda frenada:
 * el carro NO avanza. El LED azul (GPIO 2) parpadea mientras corre.
 *
 * Para qué: saber si con la energía de las PILAS (sin el USB de la laptop) el driver mueve el motor.
 *   - Si las ruedas delanteras se mueven: las pilas alimentan bien al driver y el problema era el USB.
 *   - Si no se mueven: las pilas no llegan al driver (interruptor, conector, cable) o el driver está mal.
 *   - Si el LED deja de parpadear o parpadea raro cuando intenta girar: el ESP32 se reinicia (corto o
 *     las pilas no dan la corriente).
 * Después hay que volver a cargar carrito_esp32.ino para usar el carro con la Raspberry Pi.
 */
const int PWMA = 4,  AIN1 = 16, AIN2 = 17;   // tracción (se deja frenada)
const int PWMB = 23, BIN1 = 18, BIN2 = 19;   // dirección
const int STBY = 13;
const int LED = 2;

void direccion(int giro) {          // 1 izquierda, -1 derecha, 0 suelta (el resorte la centra)
  if (giro > 0)      { digitalWrite(BIN1, HIGH); digitalWrite(BIN2, LOW); }
  else if (giro < 0) { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, HIGH); }
  else               { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, LOW); }
  if (giro != 0) { analogWrite(PWMB, 255 * 70 / 100); delay(150); analogWrite(PWMB, 255 * 60 / 100); }
  else analogWrite(PWMB, 255);
}

void esperar(int ms) {              // espera parpadeando el LED
  unsigned long t = millis();
  while (millis() - t < (unsigned long)ms) {
    digitalWrite(LED, (millis() / 150) % 2);
    delay(10);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PWMA, OUTPUT); pinMode(AIN1, OUTPUT); pinMode(AIN2, OUTPUT);
  pinMode(PWMB, OUTPUT); pinMode(BIN1, OUTPUT); pinMode(BIN2, OUTPUT);
  pinMode(STBY, OUTPUT); pinMode(LED, OUTPUT);
  digitalWrite(AIN1, HIGH); digitalWrite(AIN2, HIGH); analogWrite(PWMA, 255);   // tracción frenada
  digitalWrite(STBY, HIGH);
  Serial.println("# PRUEBA DE DIRECCION SOLA: izquierda / derecha cada segundo (traccion frenada)");
  esperar(2000);
}

void loop() {
  Serial.println("izquierda");
  direccion(1);  esperar(1000 - 150);
  direccion(0);  esperar(500);
  Serial.println("derecha");
  direccion(-1); esperar(1000 - 150);
  direccion(0);  esperar(500);
}
