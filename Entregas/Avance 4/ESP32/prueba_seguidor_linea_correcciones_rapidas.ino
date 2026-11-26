/*
  PRUEBA DE CORRECCIONES RAPIDAS
  ESP32 + TB6612FNG

  Simula un seguidor de linea:
  - Motor trasero avanza continuamente.
  - Motor delantero alterna correcciones muy cortas:
    izquierda -> libre -> derecha -> libre.
  - Se deja una pequena pausa libre entre sentidos.

  Cableado:
    PWMA -> GPIO 4
    AIN1 -> GPIO 16
    AIN2 -> GPIO 17
    STBY -> GPIO 13
    BIN1 -> GPIO 18
    BIN2 -> GPIO 19
    PWMB -> GPIO 23

  Monitor Serie 115200:
    i = iniciar
    p = detener

  Sin computadora:
    espera 5 s al encender y empieza automaticamente.
*/

const int PWMA = 4;
const int AIN1 = 16;
const int AIN2 = 17;

const int STBY = 13;

const int BIN1 = 18;
const int BIN2 = 19;
const int PWMB = 23;

const int VELOCIDAD_TRASERA = 80;               // 0-255
const unsigned long TIEMPO_GIRO_MS = 80;        // correccion corta
const unsigned long TIEMPO_CENTRO_MS = 60;      // pausa libre
const unsigned long TIEMPO_PRUEBA_MS = 30000;   // 30 s
const unsigned long ESPERA_INICIAL_MS = 5000;   // 5 s

bool pruebaActiva = false;
unsigned long inicioPrueba = 0;

void iniciarTrasero() {
  digitalWrite(AIN1, HIGH);
  digitalWrite(AIN2, LOW);
  analogWrite(PWMA, VELOCIDAD_TRASERA);
}

void detenerTrasero() {
  analogWrite(PWMA, 255);
  digitalWrite(AIN1, LOW);
  digitalWrite(AIN2, LOW);
}

void liberarDireccion() {
  analogWrite(PWMB, 255);
  digitalWrite(BIN1, LOW);
  digitalWrite(BIN2, LOW);
}

void izquierda() {
  analogWrite(PWMB, 255);
  digitalWrite(BIN1, HIGH);
  digitalWrite(BIN2, LOW);
}

void derecha() {
  analogWrite(PWMB, 255);
  digitalWrite(BIN1, LOW);
  digitalWrite(BIN2, HIGH);
}

void iniciarPrueba() {
  liberarDireccion();
  iniciarTrasero();

  pruebaActiva = true;
  inicioPrueba = millis();

  Serial.println(">> PRUEBA INICIADA");
  Serial.println(">> Correcciones rapidas activas");
}

void detenerTodo() {
  detenerTrasero();
  liberarDireccion();
  pruebaActiva = false;

  Serial.println(">> PRUEBA DETENIDA");
}

void setup() {
  Serial.begin(115200);

  pinMode(PWMA, OUTPUT);
  pinMode(AIN1, OUTPUT);
  pinMode(AIN2, OUTPUT);

  pinMode(STBY, OUTPUT);

  pinMode(BIN1, OUTPUT);
  pinMode(BIN2, OUTPUT);
  pinMode(PWMB, OUTPUT);

  digitalWrite(AIN1, LOW);
  digitalWrite(AIN2, LOW);
  digitalWrite(BIN1, LOW);
  digitalWrite(BIN2, LOW);

  analogWrite(PWMA, 0);
  analogWrite(PWMB, 0);

  digitalWrite(STBY, HIGH);

  detenerTodo();

  Serial.println();
  Serial.println("=== PRUEBA CORRECCIONES RAPIDAS ===");
  Serial.println("i = iniciar");
  Serial.println("p = detener");
  Serial.println("Arranque automatico en 5 segundos...");

  delay(ESPERA_INICIAL_MS);
  iniciarPrueba();
}

void loop() {
  if (Serial.available() > 0) {
    char comando = Serial.read();

    if (comando == 'i' || comando == 'I') {
      iniciarPrueba();
    }

    if (comando == 'p' || comando == 'P') {
      detenerTodo();
    }
  }

  if (!pruebaActiva) {
    return;
  }

  if (millis() - inicioPrueba >= TIEMPO_PRUEBA_MS) {
    detenerTodo();
    Serial.println(">> PRUEBA COMPLETADA");
    return;
  }

  izquierda();
  delay(TIEMPO_GIRO_MS);

  liberarDireccion();
  delay(TIEMPO_CENTRO_MS);

  derecha();
  delay(TIEMPO_GIRO_MS);

  liberarDireccion();
  delay(TIEMPO_CENTRO_MS);
}
