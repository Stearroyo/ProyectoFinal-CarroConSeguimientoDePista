/*
 * Carrito seguidor de línea - firmware del ESP32 (Q-learning + colores)
 * ---------------------------------------------------------------------
 * Hardware (el mismo del repositorio del proyecto):
 *   ESP32-WROOM-32
 *   2 x TCRT5000 sueltos: izquierdo en GPIO 32, derecho en GPIO 35
 *     (sobre blanco el valor es bajo y sobre la cinta es alto; la Pi lo calibra)
 *   Sensor de color TCS3200: S0 25, S1 26, S2 27, S3 33, OUT 34
 *   TB6612FNG:
 *     motor A = tracción trasera:  PWMA 4, AIN1 16, AIN2 17
 *     motor B = dirección (DC con resorte): PWMB 23, BIN1 18, BIN2 19
 *     STBY 13
 *
 * PROTOCOLO con la Raspberry Pi (USB, 115200):
 *   ESP -> Pi, 20 veces por segundo:
 *       S,<ir_izq>,<ir_der>,<color>,<rojos>,<verdes>,<azules>,<amarillos>\n
 *         ir_*   = valores crudos 0..4095
 *         color  = color confirmado: 0 negro, 1 blanco, 2 rojo, 3 verde, 4 azul, 5 amarillo,
 *                  -1 todavía no hay. AMARILLO = marca de BIFURCACIÓN (la Pi frena y pregunta la rama)
 *         rojos, verdes, azules, amarillos = cuántos segmentos de cada color ha pasado
 *   Pi -> ESP:
 *       M,<direccion>,<giro>\n   direccion: 1 adelante, -1 atrás, 0 frenar,
 *                                -2 atrás LENTO (la acción "retroceder" de un color: PWM rl)
 *                                giro:      1 izquierda, 0 centro (soltar), -1 derecha
 *       V,<1 o 2>\n              velocidad 1 (normal) o 2 (rápida)
 *       R\n                      contadores de colores en 0
 *       K,<0..5>\n               CALIBRAR COLOR: mide lo que tiene debajo el sensor y lo guarda como
 *                                0 negro, 1 blanco, 2 rojo, 3 verde, 4 azul, 5 amarillo
 *                                (queda guardado aunque se apague)
 *                                responde K,<i>,<r>,<g>,<b>
 *       K,L\n                    lista la tabla de colores (K,<i>,<r>,<g>,<b> por cada uno)
 *       K,B\n                    borra la calibración guardada (vuelve a la tabla de abajo)
 *       C\n                      una lectura cruda: C,<r>,<g>,<b>,<color que clasifica>
 *       A,<clave>,<valor>\n      AJUSTE guardado (la interfaz lo hace con + / -). Responde A,<clave>,<valor>,<min>,<max>
 *                                v1 PWM velocidad 1   v2 PWM velocidad 2 (solo con las ruedas rectas)
 *                                vr PWM reversa   rl PWM de la reversa lenta (acción retroceder)
 *                                eg PWM extra con las ruedas giradas
 *                                gd golpe de la dirección %   sd sostén %   sr sostén a la DERECHA % (0 = igual)
 *                                ip PWM del impulso al arrancar (0 = sin impulso)   im ms del impulso
 *                                si 1 = sensores de la cinta intercambiados   di 1 = dirección invertida
 *                                (si no se cambian, se usan los mismos que guardó carrito_solo.ino: órdenes y / x)
 *       A,L\n                    lista los ajustes      A,B\n  vuelve a los de fábrica
 *   Seguridad: si no llega ninguna orden M en 300 ms, frena.
 *
 * CALIBRAR EL COLOR: desde la Raspberry con  python3 pi_calibrar_color.py  (usa K,i). Queda guardado en
 * el ESP32. La tabla de abajo es solo la de fábrica (la del programa del proyecto).
 */
#include <Preferences.h>
Preferences prefs;

// ------------------------- Configuración -------------------------
const int PIN_IR_IZQ = 32;
const int PIN_IR_DER = 35;
const int MUESTRAS = 8;                // promedio para bajar el ruido

const int PWMA = 4,  AIN1 = 16, AIN2 = 17;   // tracción
const int PWMB = 23, BIN1 = 18, BIN2 = 19;   // dirección
const int STBY = 13;

const int PIN_S0 = 25, PIN_S1 = 26, PIN_S2 = 27, PIN_S3 = 33, PIN_OUT = 34;   // TCS3200

// AJUSTES: se cambian desde la interfaz de la Pi (ventana "Ajustes del carro", orden A) y quedan guardados.
//   - velocidad: con 80 no avanza; con 120 se trababa en las curvas (29/11/2026)
//   - dirección (igual que carrito_solo.ino): golpe % durante GOLPE_MS para llegar al tope y luego sostén %.
//     Diagnóstico del 29/11/2026: con la dirección al 80-100 % el ESP32 se reinicia en ~1 s; con 65 % no.
//     Por eso el golpe tiene un máximo de 75 %.
//   - impulso de la tracción al arrancar o cambiar de sentido (vence la fricción)
struct Ajuste { const char* clave; int valor; int defecto; int minimo; int maximo; };
Ajuste ajustes[] = {
  {"v1", 140, 140, 60, 255},   // PWM velocidad 1
  {"v2", 190, 190, 60, 255},   // PWM velocidad 2: se usa con las ruedas RECTAS (al girar, la 1)
  {"vr", 140, 140, 60, 255},   // PWM reversa
  {"rl", 120, 120, 60, 255},   // PWM de la reversa LENTA (acción retroceder de un color)
  {"eg",  20,  20,  0, 100},   // PWM extra con las ruedas giradas
  {"gd",  65,  65, 30,  75},   // golpe de la dirección, %
  {"sd",  60,  60, 30,  90},   // sostén de la dirección, %
  {"sr",   0,   0,  0,  90},   // sostén a la DERECHA, % (0 = igual que sd)
  {"ip", 200, 200,  0, 255},   // PWM del impulso (0 = sin impulso)
  {"im",  80,  80, 10, 300},   // duración del impulso, ms
  {"si",   0,   0,  0,   1},   // 1 = el sensor del pin 32 está a la DERECHA del carro (se intercambian)
  {"di",   0,   0,  0,   1},   // 1 = "izquierda" gira las ruedas a la derecha
};
const int N_AJUSTES = sizeof(ajustes) / sizeof(ajustes[0]);
enum { A_V1, A_V2, A_VR, A_RL, A_EG, A_GD, A_SD, A_SR, A_IP, A_IM, A_SI, A_DI };
#define AJ(i) (ajustes[i].valor)
const unsigned long GOLPE_MS = 150;
const bool TRACCION_INVERTIDA  = false;  // true si "adelante" va hacia atrás

const unsigned long PERIODO_MS  = 50;    // 20 lecturas por segundo (DT = 0,05 s del simulador)
const unsigned long WATCHDOG_MS = 300;   // sin órdenes por este tiempo -> frenar

// ---------------------------------------------------------------------
//  ******************  PEGAR AQUI LA CALIBRACION DEL COLOR  ******************
//  (la tabla que imprime el comando 'c' del programa del proyecto)
//  NO cambiar el orden: 0=negro 1=blanco 2=rojo 3=verde 4=azul
// ---------------------------------------------------------------------
struct ColorRef { const char* nombre; float r, g, b; };
ColorRef refs[] = {
  {"NEGRO",   1264,  1021,  1099},
  {"BLANCO",  5094,  3993,  4176},
  {"ROJO",    3729,  1408,  1627},
  {"VERDE",   2133,  1834,  1664},
  {"AZUL",    1886,  1587,  2056},
  {"AMARILLO", 4900,  3700,  2300}     // aproximado: CALIBRAR con la marca real (K,5)
};
// ------------------  FIN DE LA PARTE PARA PEGAR  -------------------
const int N_REFS = 6, I_NEGRO = 0, I_BLANCO = 1, I_ROJO = 2, I_VERDE = 3, I_AZUL = 4, I_AMARILLO = 5;
const float PESO_BRILLO = 0.25;         // solo para la distancia que se usa al calibrar (no al clasificar)
// CLASIFICACIÓN (29/11/2026): solo cuentan ROJO, VERDE, AZUL y AMARILLO. El blanco (el piso) y el negro son
// "nada": el sensor va al lado de la cinta y casi siempre ve el piso. Se compara solo el TONO (proporción de
// R, G y B respecto al blanco calibrado), no el brillo, así una marca se reconoce aunque cambie la altura o
// la luz. El color se lee lo más seguido posible (~60-100 veces por segundo) para no perder segmentos de 5 cm.
const int LECTURAS_IGUALES = 3;        // lecturas seguidas del mismo color para aceptarlo (~30-50 ms)
const int PULSOS_COLOR = 10;           // pulsos que se miden por filtro (menos = más rápido)

int nivelVelocidad = 1;               // 1 o 2 (orden V)
bool reversaLenta = false;            // M,-2: la reversa de la acción "retroceder"

// ------------------------- Motores -------------------------
int dirActual = 0, giroActual = 0;
unsigned long tImpulso = 0, tGolpe = 0;
bool enImpulso = false, enGolpe = false;

int pwmTraccion(int dir) {
  // Velocidad 2 solo con las ruedas rectas: en el simulador, al doble también en las curvas completa 57 %
  // de las pistas; al doble solo en las rectas, 88 % (igual que sin cambiar de velocidad).
  int base;
  if (dir > 0) base = (nivelVelocidad == 2 && giroActual == 0) ? AJ(A_V2) : AJ(A_V1);
  else         base = reversaLenta ? AJ(A_RL) : AJ(A_VR);
  return min(255, base + (giroActual != 0 ? AJ(A_EG) : 0));
}
int sostenDireccion() {
  return (giroActual < 0 && AJ(A_SR) > 0) ? AJ(A_SR) : AJ(A_SD);
}

void traccion(int direccion) {
  bool cambio = direccion != dirActual;
  dirActual = direccion;
  int d = TRACCION_INVERTIDA ? -direccion : direccion;
  if (d > 0)      { digitalWrite(AIN1, HIGH); digitalWrite(AIN2, LOW); }
  else if (d < 0) { digitalWrite(AIN1, LOW);  digitalWrite(AIN2, HIGH); }
  else {
    digitalWrite(AIN1, HIGH); digitalWrite(AIN2, HIGH);   // freno corto del TB6612
    analogWrite(PWMA, 255); enImpulso = false;
    return;
  }
  if (cambio && AJ(A_IP) > 0) { analogWrite(PWMA, max(AJ(A_IP), pwmTraccion(direccion))); tImpulso = millis(); enImpulso = true; }
  else if (cambio) analogWrite(PWMA, pwmTraccion(direccion));
  else if (!enImpulso) analogWrite(PWMA, pwmTraccion(direccion));
}

void direccion(int giro) {
  bool cambio = giro != giroActual;
  giroActual = giro;
  if (AJ(A_DI)) giro = -giro;
  if (giro > 0)      { digitalWrite(BIN1, HIGH); digitalWrite(BIN2, LOW); }   // izquierda
  else if (giro < 0) { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, HIGH); }  // derecha
  else {                             // centro: soltar, el resorte regresa las ruedas
    digitalWrite(BIN1, LOW);  digitalWrite(BIN2, LOW);
    analogWrite(PWMB, 255); enGolpe = false;
    return;
  }
  if (cambio) { analogWrite(PWMB, 255 * AJ(A_GD) / 100); tGolpe = millis(); enGolpe = true; }
}

// se llama en cada vuelta del loop: termina el impulso de la tracción y el golpe de la dirección
void actualizarMotores() {
  unsigned long ahora = millis();
  if (enImpulso && ahora - tImpulso >= (unsigned long)AJ(A_IM)) { analogWrite(PWMA, pwmTraccion(dirActual)); enImpulso = false; }
  if (enGolpe && ahora - tGolpe >= GOLPE_MS) { analogWrite(PWMB, 255 * sostenDireccion() / 100); enGolpe = false; }
}

// ------------------------- Infrarrojos -------------------------
int leer(int pin) {
  long suma = 0;
  for (int i = 0; i < MUESTRAS; i++) suma += analogRead(pin);
  return suma / MUESTRAS;
}

// ------------------------- Color (TCS3200, igual que el código del proyecto) -------------------------
volatile uint32_t pulsos = 0;
void IRAM_ATTR isrPulso() { pulsos++; }

// frecuencia en Hz con un filtro; mide cuánto tardan PULSOS_COLOR pulsos (máx. ~25 ms)
float leerFiltro(int s2, int s3) {
  digitalWrite(PIN_S2, s2); digitalWrite(PIN_S3, s3);
  delayMicroseconds(500);
  uint32_t p0 = pulsos; unsigned long t0 = micros();
  while (pulsos == p0) { if (micros() - t0 > 10000) return 0; }
  p0 = pulsos; t0 = micros();
  while (pulsos - p0 < (uint32_t)PULSOS_COLOR) { if (micros() - t0 > 15000) break; }
  unsigned long dt = micros() - t0; uint32_t n = pulsos - p0;
  if (n == 0 || dt == 0) return 0;
  return n * 1000000.0 / dt;
}

void caracteristicas(float r, float g, float b, float &pr, float &pg, float &pb, float &brillo) {
  float rn = r / refs[I_BLANCO].r, gn = g / refs[I_BLANCO].g, bn = b / refs[I_BLANCO].b;
  float suma = rn + gn + bn;
  if (suma <= 0) { pr = pg = pb = brillo = 0; return; }
  pr = rn / suma; pg = gn / suma; pb = bn / suma; brillo = suma / 3.0;
}

float distancia(float r1, float g1, float b1, float r2, float g2, float b2) {
  float a, b, c, d, e, f, g, h;
  caracteristicas(r1, g1, b1, a, b, c, d);
  caracteristicas(r2, g2, b2, e, f, g, h);
  return (a - e) * (a - e) + (b - f) * (b - f) + (c - g) * (c - g)
       + PESO_BRILLO * PESO_BRILLO * (d - h) * (d - h);
}

int colorEstable = -1, colorAnterior = -1, iguales = 0, colorEstableAnterior = -1;
float refR = 0, refG = 0, refB = 0;
int cuentaRojo = 0, cuentaVerde = 0, cuentaAzul = 0, cuentaAmarillo = 0;

float distanciaTono(float r1, float g1, float b1, float r2, float g2, float b2) {
  float a, b, c, d, e, f, g, h;
  caracteristicas(r1, g1, b1, a, b, c, d);
  caracteristicas(r2, g2, b2, e, f, g, h);
  return (a - e) * (a - e) + (b - f) * (b - f) + (c - g) * (c - g);
}

// Devuelve I_BLANCO ("nada": piso, negro o cualquier gris) o I_ROJO / I_VERDE / I_AZUL / I_AMARILLO.
// CLASIFICACIÓN POR MEZCLA (30/11/2026). El sensor ve una zona del tamaño de una moneda: en la orilla de una
// marca ve PARTE color y PARTE piso. Rojo + blanco tiene casi la misma proporción R:G:B que el amarillo, así
// que comparando solo el tono las orillas del rojo salían AMARILLO. Ahora, para cada color, se busca la mejor
// mezcla  lectura ~ p * color + q * blanco  (mínimos cuadrados, todo relativo al blanco calibrado, así no
// importa el brillo) y se elige el color que mejor explica la lectura. Cuenta solo si la parte de color es
// al menos ALFA_MIN; si no, es piso ("blanco"). En una simulación con la calibración real: la orilla del rojo
// (60-70 % rojo) da ROJO (antes AMARILLO) y nunca confunde un color con otro (si duda, dice blanco).
const float ALFA_MIN = 0.35;            // fracción mínima de color en la mezcla para contarlo
const float RESIDUO_MAX = 0.06;         // error relativo máximo de la mezcla
int clasificar(float r, float g, float b) {
  float m[3] = {r / refs[I_BLANCO].r, g / refs[I_BLANCO].g, b / refs[I_BLANCO].b};
  float mm = m[0] * m[0] + m[1] * m[1] + m[2] * m[2];
  if (mm <= 0) return I_BLANCO;
  const int candidatos[] = {I_ROJO, I_VERDE, I_AZUL, I_AMARILLO};
  int mejor = I_BLANCO; float menor = 1e9, alfaMejor = 0;
  for (int k = 0; k < 4; k++) {
    int i = candidatos[k];
    float c[3] = {refs[i].r / refs[I_BLANCO].r, refs[i].g / refs[I_BLANCO].g, refs[i].b / refs[I_BLANCO].b};
    float a11 = c[0] * c[0] + c[1] * c[1] + c[2] * c[2], a12 = c[0] + c[1] + c[2], a22 = 3.0;
    float b1 = c[0] * m[0] + c[1] * m[1] + c[2] * m[2], b2 = m[0] + m[1] + m[2];
    float det = a11 * a22 - a12 * a12;
    if (fabsf(det) < 1e-9) continue;
    float p = (b1 * a22 - a12 * b2) / det, q = (a11 * b2 - a12 * b1) / det;
    if (p < 0) { p = 0; q = b2 / 3.0; }
    if (q < 0) { q = 0; p = b1 / a11; }
    float res = 0;
    for (int j = 0; j < 3; j++) { float e = m[j] - (p * c[j] + q); res += e * e; }
    res /= mm;
    float parteColor = p * a12 / 3.0;
    float alfa = parteColor / fmaxf(1e-9, parteColor + q);
    if (i == colorEstable) res *= 0.7;         // histéresis
    if (res < menor) { menor = res; mejor = i; alfaMejor = alfa; }
  }
  float alfaMin = (mejor == colorEstable) ? ALFA_MIN * 0.7 : ALFA_MIN;
  if (mejor == I_BLANCO || alfaMejor < alfaMin || menor > RESIDUO_MAX) return I_BLANCO;
  return mejor;
}
void actualizarColor() {
  float r = leerFiltro(LOW, LOW), g = leerFiltro(HIGH, HIGH), b = leerFiltro(LOW, HIGH);
  if (r == 0 || g == 0 || b == 0) return;      // sensor sin respuesta
  int c = clasificar(r, g, b);
  if (c == colorAnterior) iguales++;
  else iguales = 1;
  colorAnterior = c;
  if (iguales >= LECTURAS_IGUALES) colorEstable = c;
  if (colorEstable != colorEstableAnterior) {    // contar segmentos al ENTRAR a un color
    if (colorEstable == I_ROJO)  cuentaRojo++;
    if (colorEstable == I_VERDE) cuentaVerde++;
    if (colorEstable == I_AZUL)  cuentaAzul++;
    if (colorEstable == I_AMARILLO) cuentaAmarillo++;
    colorEstableAnterior = colorEstable;
  }
}

// ------------------------- Calibración del color (guardada) -------------------------
void cargarColores() {
  prefs.begin("colores", true);
  if (prefs.getBool("ok", false)) {
    for (int i = 0; i < N_REFS; i++) {
      char k[4];
      snprintf(k, sizeof k, "r%d", i); refs[i].r = prefs.getFloat(k, refs[i].r);
      snprintf(k, sizeof k, "g%d", i); refs[i].g = prefs.getFloat(k, refs[i].g);
      snprintf(k, sizeof k, "b%d", i); refs[i].b = prefs.getFloat(k, refs[i].b);
    }
  }
  prefs.end();
}

void imprimirColor(int i) {
  Serial.printf("K,%d,%.0f,%.0f,%.0f,%s\n", i, refs[i].r, refs[i].g, refs[i].b, refs[i].nombre);
}

void calibrarColor(int i) {          // promedio de 20 lecturas buenas del color que tiene debajo
  float sr = 0, sg = 0, sb = 0; int n = 0;
  unsigned long t0 = millis();
  while (n < 20 && millis() - t0 < 3000) {
    float r = leerFiltro(LOW, LOW), g = leerFiltro(HIGH, HIGH), b = leerFiltro(LOW, HIGH);
    if (r > 0 && g > 0 && b > 0) { sr += r; sg += g; sb += b; n++; }
  }
  if (n < 5) { Serial.println("K,ERROR,el sensor de color no responde"); return; }
  refs[i].r = sr / n; refs[i].g = sg / n; refs[i].b = sb / n;
  prefs.begin("colores", false);
  char k[4];
  snprintf(k, sizeof k, "r%d", i); prefs.putFloat(k, refs[i].r);
  snprintf(k, sizeof k, "g%d", i); prefs.putFloat(k, refs[i].g);
  snprintf(k, sizeof k, "b%d", i); prefs.putFloat(k, refs[i].b);
  prefs.putBool("ok", true);
  prefs.end();
  colorEstable = -1; iguales = 0;   // volver a confirmar el color con la tabla nueva
  imprimirColor(i);
}

// ------------------------- Ajustes guardados -------------------------
void imprimirAjuste(int i) {
  Serial.printf("A,%s,%d,%d,%d\n", ajustes[i].clave, ajustes[i].valor, ajustes[i].minimo, ajustes[i].maximo);
}
void cargarAjustes() {
  // por defecto, los mismos sensores/dirección que dejó configurados carrito_solo.ino (órdenes y / x)
  prefs.begin("carrito", true);
  ajustes[A_SI].defecto = prefs.getBool("senInv", false) ? 1 : 0;
  ajustes[A_DI].defecto = prefs.getBool("dirInv", false) ? 1 : 0;
  prefs.end();
  prefs.begin("ajustes", true);
  for (int i = 0; i < N_AJUSTES; i++)
    ajustes[i].valor = constrain(prefs.getInt(ajustes[i].clave, ajustes[i].defecto), ajustes[i].minimo, ajustes[i].maximo);
  prefs.end();
}
void ordenAjuste(const char* t) {       // "L", "B" o "<clave>,<valor>"
  if (t[0] == 'L' && t[1] == 0) { for (int i = 0; i < N_AJUSTES; i++) imprimirAjuste(i); return; }
  if (t[0] == 'B' && t[1] == 0) {
    prefs.begin("ajustes", false); prefs.clear(); prefs.end();
    for (int i = 0; i < N_AJUSTES; i++) { ajustes[i].valor = ajustes[i].defecto; imprimirAjuste(i); }
    return;
  }
  char clave[4] = {0}; int v;
  if (sscanf(t, "%3[a-z0-9],%d", clave, &v) != 2) return;
  for (int i = 0; i < N_AJUSTES; i++) {
    if (strcmp(clave, ajustes[i].clave) == 0) {
      ajustes[i].valor = constrain(v, ajustes[i].minimo, ajustes[i].maximo);
      prefs.begin("ajustes", false); prefs.putInt(ajustes[i].clave, ajustes[i].valor); prefs.end();
      if (dirActual != 0 && !enImpulso) analogWrite(PWMA, pwmTraccion(dirActual));   // se nota al instante
      imprimirAjuste(i);
      return;
    }
  }
}

// ------------------------- Comunicación -------------------------
char linea[32];
int largo = 0;
unsigned long ultimaOrden = 0;
bool frenado = true;

void procesarLinea(const char *txt) {
  int d, s;
  if (sscanf(txt, "M,%d,%d", &d, &s) == 2) {
    d = constrain(d, -2, 1);
    s = constrain(s, -1, 1);
    reversaLenta = (d == -2);
    if (d == -2) d = -1;
    direccion(s);
    traccion(d);
    ultimaOrden = millis();
    frenado = (d == 0);
  } else if (sscanf(txt, "V,%d", &d) == 1) {
    nivelVelocidad = (d == 2) ? 2 : 1;
    if (dirActual > 0 && !enImpulso) analogWrite(PWMA, pwmTraccion(dirActual));
    Serial.printf("# velocidad %d (PWM %d)\n", nivelVelocidad, nivelVelocidad == 2 ? AJ(A_V2) : AJ(A_V1));
  } else if (txt[0] == 'A' && txt[1] == ',') {
    ordenAjuste(txt + 2);
  } else if (txt[0] == 'R' && txt[1] == 0) {
    cuentaRojo = cuentaVerde = cuentaAzul = cuentaAmarillo = 0;
    Serial.println("# contadores en 0");
  } else if (txt[0] == 'K' && txt[1] == ',') {
    if (!frenado) { traccion(0); direccion(0); frenado = true; }   // calibrar siempre con el carro quieto
    char op = txt[2];
    if (op >= '0' && op <= '5' && txt[3] == 0) calibrarColor(op - '0');
    else if (op == 'L') { for (int i = 0; i < N_REFS; i++) imprimirColor(i); }
    else if (op == 'B') {
      prefs.begin("colores", false); prefs.clear(); prefs.end();
      Serial.println("K,BORRADA,se usa la tabla de fabrica al reiniciar");
    }
  } else if (txt[0] == 'C' && txt[1] == 0) {
    float r = leerFiltro(LOW, LOW), g = leerFiltro(HIGH, HIGH), b = leerFiltro(LOW, HIGH);
    Serial.printf("C,%.0f,%.0f,%.0f,%d\n", r, g, b, (r > 0 && g > 0 && b > 0) ? clasificar(r, g, b) : -1);
  }
}

void leerSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (largo > 0) { linea[largo] = 0; procesarLinea(linea); largo = 0; }
    } else if (largo < (int)sizeof(linea) - 1) {
      linea[largo++] = c;
    } else {
      largo = 0;  // línea demasiado larga: descartar
    }
  }
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);    // rango de 0 a ~3,1 V
  pinMode(AIN1, OUTPUT); pinMode(AIN2, OUTPUT); pinMode(PWMA, OUTPUT);
  pinMode(BIN1, OUTPUT); pinMode(BIN2, OUTPUT); pinMode(PWMB, OUTPUT);
  pinMode(STBY, OUTPUT);
  digitalWrite(STBY, HIGH);
  pinMode(PIN_S0, OUTPUT); pinMode(PIN_S1, OUTPUT); pinMode(PIN_S2, OUTPUT); pinMode(PIN_S3, OUTPUT);
  pinMode(PIN_OUT, INPUT);
  digitalWrite(PIN_S0, HIGH); digitalWrite(PIN_S1, LOW);   // escala de frecuencia al 20 %
  attachInterrupt(digitalPinToInterrupt(PIN_OUT), isrPulso, RISING);
  traccion(0);
  direccion(0);
  cargarColores();
  cargarAjustes();
  Serial.printf("# carrito_esp32 listo (sensores %s, direccion %s)\n", AJ(A_SI) ? "INTERCAMBIADOS" : "normales",
                AJ(A_DI) ? "INVERTIDA" : "normal");
}

void loop() {
  static unsigned long proxima = 0;
  leerSerial();
  actualizarMotores();

  if (!frenado && millis() - ultimaOrden > WATCHDOG_MS) {   // la Pi dejó de mandar órdenes
    traccion(0);
    direccion(0);
    frenado = true;
    Serial.println("# watchdog: motor frenado");
  }

  unsigned long ahora = millis();
  if ((long)(ahora - proxima) >= 0) {
    proxima = ahora + PERIODO_MS;
    int izq = leer(PIN_IR_IZQ);
    int der = leer(PIN_IR_DER);
    if (AJ(A_SI)) { int x = izq; izq = der; der = x; }   // izquierda/derecha del CARRO
    Serial.printf("S,%d,%d,%d,%d,%d,%d,%d\n", izq, der, colorEstable, cuentaRojo, cuentaVerde, cuentaAzul,
                  cuentaAmarillo);
  } else {
    actualizarColor();               // ~5-15 ms cada una: entre dos envíos se lee el color varias veces
  }
}
