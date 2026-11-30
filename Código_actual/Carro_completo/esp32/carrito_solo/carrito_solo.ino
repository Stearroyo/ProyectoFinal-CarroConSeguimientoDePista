/*
 * CARRITO SOLO CON EL ESP32 - seguidor de línea autónomo (sin Raspberry Pi)
 * -------------------------------------------------------------------------
 * Sigue la cinta con el CONDUCTOR PREDICTIVO (el mismo de conductor_predictivo.py, portado a C++):
 * recuerda de qué lado perdió la cinta y hace una maniobra sostenida hacia ese lado
 * (reversa con la nariz hacia ese lado y luego adelante al tope), en vez de microajustes.
 * No sabe nada de la pista: solo usa los dos sensores.
 *
 * Hardware (el del proyecto):
 *   TCRT5000 izquierdo GPIO 32, derecho GPIO 35 (blanco = valor bajo, cinta = alto; se calibra)
 *   TB6612: tracción PWMA 4, AIN1 16, AIN2 17 | dirección PWMB 23, BIN1 18, BIN2 19 | STBY 13
 *   Botón BOOT de la placa (GPIO 0): arrancar / parar sin la computadora
 *
 * MONITOR SERIE (115200, "Nueva línea"). Escribir la letra y Enter:
 *   u = calibrar sensores (una vez; queda guardado aunque se apague)
 *   v = ver los sensores en vivo (otra vez v para dejar de ver)
 *   i = iniciar (arranca 2 s después)        p = parar
 *   c = cambiar de conductor: predictivo <-> regla simple (para comparar)
 *   + / - = subir / bajar la velocidad (PWM de 10 en 10)
 *   l = registro: imprime cada paso (tiempo, sensores, acción, modo) para analizarlo después
 *   m = menú
 * BOTÓN BOOT: con el carro detenido, arranca a los 2 s; andando, lo para.
 *
 * Seguridad: se detiene solo si pasa SIN_LINEA_MS sin ver la cinta o al llegar a TIEMPO_MAX_MS.
 */
#include <Preferences.h>
#include <esp_system.h>

// ------------------------- Pines y ajustes -------------------------
const int PIN_IR_IZQ = 32, PIN_IR_DER = 35;
const int PWMA = 4,  AIN1 = 16, AIN2 = 17;   // tracción
const int PWMB = 23, BIN1 = 18, BIN2 = 19;   // dirección
const int STBY = 13;
const int PIN_BOTON = 0;                     // botón BOOT
const int LED = 2;

int velocidad = 140;                         // PWM adelante (con 80 no avanza; con 120 se trababa en las
int velocidadReversa = 140;                  // curvas, 29/11/2026). Se cambia con + / - y queda guardado
// Se cambian con las órdenes x (dirección) e y (sensores) y quedan guardadas:
bool DIRECCION_INVERTIDA = false;            // true si "izquierda" gira a la derecha
bool SENSORES_INVERTIDOS = false;            // true si el sensor del pin 32 está a la DERECHA del carro
const bool TRACCION_INVERTIDA  = false;      // true si "adelante" va hacia atrás

const unsigned long PERIODO_MS   = 50;       // 20 decisiones por segundo (igual que el simulador)
const unsigned long SIN_LINEA_MS = 5000;     // se detiene si pasa esto sin ver la cinta
const unsigned long TIEMPO_MAX_MS = 180000;  // 3 minutos máximo por corrida
const unsigned long ESPERA_ARRANQUE_MS = 2000;

#include "conductor.h"

// ------------------------- Motores -------------------------
//  - tracción: IMPULSO al arrancar o cambiar de sentido: impulsoPwm durante impulsoMs (vence la fricción
//    para que arranque aunque vaya lento) y luego la velocidad normal. Con impulsoPwm = 0 (orden k0)
//    arranca suave a media potencia, por si el impulso reinicia el ESP32 por bajada de voltaje.
//  - dirección: empuja al 100 % durante GOLPE_MS para llegar al tope y luego sostiene con
//    fuerzaDireccion % (el motor queda trabado contra el tope y es cuando más corriente jala).
//  - si el carro parece TRABADO (ver detectarTrabado), se repite el impulso; si se vuelve a trabar
//    enseguida, el impulso es más fuerte (impulsoPwm + 40, el doble de largo).
//  - con las ruedas giradas la tracción lleva extraGiro de PWM de más (orden h): al tope el carro
//    frena mucho y con PWM 120 se quedaba trabado 2-3 s en las curvas (registros del 29/11/2026).
//  - fuerzaDerecha (orden n): fuerza para sostener el giro a la DERECHA, que gira menos que la izquierda.
//    0 = la misma que fuerzaDireccion.
const unsigned long ARRANQUE_SUAVE_MS = 30;
const unsigned long GOLPE_MS = 150;
int fuerzaDireccion = 80;                    // % para sostener el giro (orden f, se guarda)
int golpeDireccion = 65;                     // % del golpe inicial de la dirección (orden g, se guarda).
                                             // Diagnóstico 29/11/2026 (carro levantado): con 80 % o más el
                                             // motor de dirección reinicia el ESP32 en ~1 s; con 65 % no.
int extraGiro = 20;                          // PWM extra de tracción con las ruedas giradas (orden h)
int fuerzaDerecha = 0;                       // % para sostener a la derecha (orden n; 0 = igual que f)
int giroLogico = 0;                          // giro pedido (1 izq, -1 der), antes de invertir
int impulsoPwm = 200;                        // PWM del impulso (orden k; 0 = sin impulso)
int impulsoMs = 80;                          // duración del impulso (orden j)
int dirTraccion = 0, dirGiro = 0;
unsigned long tTraccion = 0, tGiro = 0;
bool tracSuave = false, giroGolpe = false;
unsigned long durTraccion = ARRANQUE_SUAVE_MS;

int pwmTraccion(int dir) {
  int base = dir > 0 ? velocidad : velocidadReversa;
  return min(255, base + (giroLogico != 0 ? extraGiro : 0));
}
int fuerzaSostenDerecha() { return fuerzaDerecha > 0 ? fuerzaDerecha : fuerzaDireccion; }
int fuerzaSosten() { return giroLogico < 0 ? fuerzaSostenDerecha() : fuerzaDireccion; }

void darImpulso(bool fuerte = false) {       // (re)arranca la tracción con fuerza
  if (dirTraccion == 0) return;
  if (fuerte && impulsoPwm > 0) {
    analogWrite(PWMA, min(255, max(impulsoPwm + 40, pwmTraccion(dirTraccion))));
    durTraccion = min(300UL, (unsigned long)impulsoMs * 2);
  }
  else if (impulsoPwm > 0) { analogWrite(PWMA, max(impulsoPwm, pwmTraccion(dirTraccion))); durTraccion = impulsoMs; }
  else                { analogWrite(PWMA, pwmTraccion(dirTraccion) / 2); durTraccion = ARRANQUE_SUAVE_MS; }
  tTraccion = millis(); tracSuave = true;
}

void traccion(int dir) {
  if (TRACCION_INVERTIDA) dir = -dir;
  bool cambio = dir != dirTraccion;
  dirTraccion = dir;
  if (dir > 0)      { digitalWrite(AIN1, HIGH); digitalWrite(AIN2, LOW); }
  else if (dir < 0) { digitalWrite(AIN1, LOW);  digitalWrite(AIN2, HIGH); }
  else              { digitalWrite(AIN1, HIGH); digitalWrite(AIN2, HIGH); analogWrite(PWMA, 255); tracSuave = false; return; }   // freno
  if (cambio) darImpulso();
  else if (!tracSuave) analogWrite(PWMA, pwmTraccion(dir));   // el PWM cambia si se giraron las ruedas
}
void direccion(int giro) {
  giroLogico = giro;
  if (DIRECCION_INVERTIDA) giro = -giro;
  bool cambio = giro != dirGiro;
  dirGiro = giro;
  if (giro > 0)      { digitalWrite(BIN1, HIGH); digitalWrite(BIN2, LOW); }
  else if (giro < 0) { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, HIGH); }
  else               { digitalWrite(BIN1, LOW);  digitalWrite(BIN2, LOW);  analogWrite(PWMB, 255); giroGolpe = false; return; }   // soltar
  if (cambio) { analogWrite(PWMB, 255 * golpeDireccion / 100); tGiro = millis(); giroGolpe = true; }
}
// se llama en cada vuelta del loop: termina el arranque suave y el golpe de dirección
void actualizarMotores() {
  unsigned long ahora = millis();
  if (tracSuave && ahora - tTraccion >= durTraccion) { analogWrite(PWMA, pwmTraccion(dirTraccion)); tracSuave = false; }
  if (giroGolpe && ahora - tGiro >= GOLPE_MS) { analogWrite(PWMB, 255 * fuerzaSosten() / 100); giroGolpe = false; }
}
void ejecutar(int a) { direccion(accionGiro(a)); traccion(accionDir(a)); }
void parar() { traccion(0); direccion(0); }
void esperarMs(unsigned long ms) { unsigned long t0 = millis(); while (millis() - t0 < ms) { actualizarMotores(); delay(2); } }

// ------------------------- Sensores y calibración -------------------------
Preferences prefs;
float blancoI = 1000, cintaI = 3000, blancoD = 1000, cintaD = 3000;
bool calibrado = false;

int leerCrudo(int pin, int n = 8) { long s = 0; for (int i = 0; i < n; i++) s += analogRead(pin); return s / n; }
float normalizar(int v, float b, float c) {
  float x = (v - b) / (c - b);
  return x < 0 ? 0 : (x > 1 ? 1 : x);
}
int crudo32 = 0, crudo35 = 0;            // última lectura cruda (la usa la detección de trabado)
void leerSensores(float& l, float& r) {
  crudo32 = leerCrudo(PIN_IR_IZQ); crudo35 = leerCrudo(PIN_IR_DER);
  l = normalizar(crudo32, blancoI, cintaI);
  r = normalizar(crudo35, blancoD, cintaD);
  if (SENSORES_INVERTIDOS) { float x = l; l = r; r = x; }   // izquierda/derecha del CARRO
}

// ------------------------- Detección de trabado -------------------------
// No hay encoder, así que se usa lo único que hay: si se le manda moverse en el MISMO sentido durante
// TRABADO_PASOS pasos y las lecturas crudas casi no cambian (menos de trabadoUmbral por paso en promedio),
// el carro probablemente no se está moviendo -> se le da otro impulso. No se considera trabado si va
// centrado sobre la cinta (en una recta las lecturas son constantes aunque avance).
// Puede dar falsas alarmas en piso blanco parejo: solo cuestan un impulso corto. q0 la desactiva.
const int TRABADO_PASOS = 8;             // 0,4 s
int trabadoUmbral = 12;                  // orden q (0 = desactivada)
int deltas[TRABADO_PASOS]; int iDelta = 0, pasosMismaDir = 0, dirAnt = 0, c32Ant = -1, c35Ant = -1;
unsigned long tUltImpulso = 0;
long trabados = 0;
void reiniciarTrabado() { iDelta = 0; pasosMismaDir = 0; dirAnt = 0; c32Ant = -1; c35Ant = -1; trabados = 0; }
bool detectarTrabado(int dir, bool centrado) {
  int d = (c32Ant < 0) ? 999 : abs(crudo32 - c32Ant) + abs(crudo35 - c35Ant);
  c32Ant = crudo32; c35Ant = crudo35;
  if (dir == 0 || dir != dirAnt) { pasosMismaDir = 0; dirAnt = dir; iDelta = 0; return false; }
  deltas[iDelta % TRABADO_PASOS] = d; iDelta++; pasosMismaDir++;
  if (trabadoUmbral <= 0 || centrado || pasosMismaDir < TRABADO_PASOS) return false;
  long suma = 0; for (int i = 0; i < TRABADO_PASOS; i++) suma += deltas[i];
  if (suma >= (long)trabadoUmbral * TRABADO_PASOS || millis() - tUltImpulso < 600) return false;
  tUltImpulso = millis(); pasosMismaDir = 0; iDelta = 0;
  return true;
}

String leerLinea() {                     // espera una línea del Monitor Serie
  String s = "";
  while (true) {
    if (Serial.available()) {
      char c = Serial.read();
      if (c == '\n' || c == '\r') { if (s.length()) return s; }
      else s += c;
    }
    delay(2);
  }
}

void calibrar() {
  parar();
  Serial.println("\n===== CALIBRAR SENSORES DE LINEA =====");
  Serial.println("Paso 1 de 2: pon los DOS sensores sobre BLANCO (lejos de la cinta) y escribe s + Enter");
  leerLinea();
  int bI = leerCrudo(PIN_IR_IZQ, 200), bD = leerCrudo(PIN_IR_DER, 200);
  Serial.printf("   blanco: izq %d  der %d\n", bI, bD);
  Serial.println("Paso 2 de 2: pon el carro CENTRADO sobre la cinta (los DOS sensores encima) y escribe s + Enter");
  leerLinea();
  int nI = leerCrudo(PIN_IR_IZQ, 200), nD = leerCrudo(PIN_IR_DER, 200);
  Serial.printf("   cinta:  izq %d  der %d\n", nI, nD);
  bool ok = true;
  if (abs(nI - bI) < 300) { Serial.println("   OJO: el sensor IZQUIERDO casi no distingue. Revisa altura (2-5 mm) y conexion."); ok = false; }
  if (abs(nD - bD) < 300) { Serial.println("   OJO: el sensor DERECHO casi no distingue. Revisa altura (2-5 mm) y conexion."); ok = false; }
  if (!ok) { Serial.println("   No se guardo. Arregla y vuelve a escribir u."); return; }
  blancoI = bI; cintaI = nI; blancoD = bD; cintaD = nD; calibrado = true;
  prefs.putFloat("bI", blancoI); prefs.putFloat("cI", cintaI);
  prefs.putFloat("bD", blancoD); prefs.putFloat("cD", cintaD); prefs.putBool("ok", true);
  Serial.println("   Calibracion guardada (queda aunque se apague). Prueba con v: centrado deben dar ~1 y 1.");
}

// ------------------------- Corrida -------------------------
Percepcion perc;
Predictivo pred;
bool usarPredictivo = true;
bool autoReanudar = true;                // seguir solo si se reinicia en plena corrida (orden z)
bool andando = false, esperando = false, verSensores = false, registro = false;
unsigned long tInicio = 0, tArranque = 0, tSinLinea = 0, proxima = 0, tVer = 0;
long pasos = 0, pasosReversa = 0, maniobras = 0;
int accion = ACCION_INICIAL;

void menu() {
  Serial.println("\n======= CARRITO SOLO (ESP32) =======");
  Serial.println(" u = calibrar sensores     v = ver sensores");
  Serial.println(" i = iniciar               p = parar        (o el boton BOOT)");
  Serial.println(" c = cambiar conductor     +/- = velocidad");
  Serial.println(" l = registro paso a paso  m = menu");
  Serial.println(" t = probar direccion (izq y der)");
  Serial.println(" d = diagnostico de reinicios (d0 quieto, d1 direccion, d2 traccion, d3 todo; carro LEVANTADO)");
  Serial.printf (" o1 / o2 = circulo al tope a la izquierda / derecha (medir diametro)   g%d = golpe de la direccion (%%)\n",
                 golpeDireccion);
  Serial.printf (" z = seguir solo si se reinicia en plena corrida: %s\n", autoReanudar ? "SI" : "NO");
  Serial.println(" x = invertir direccion    y = intercambiar sensores (quedan guardados)");
  Serial.println(" f80 = fuerza de la direccion al sostener (%)   w20 = pasos para cambiar de lado (0 = nunca)");
  Serial.printf (" Fuerza direccion %d %% (derecha %d %%) | Cambiar de lado a los %d pasos de reversa\n",
                 fuerzaDireccion, fuerzaSostenDerecha(), VOLTEAR);
  Serial.printf (" n%d = fuerza al sostener a la DERECHA (0 = igual que f)   h%d = PWM extra con las ruedas giradas\n",
                 fuerzaDerecha, extraGiro);
  Serial.println(" e3 = idas y vueltas antes de la maniobra decidida (0 = nunca)");
  Serial.println(" b6 = pasos de reversa decidida   a4 = pasos de avance decidido al tope");
  Serial.printf (" r%d = pasos maximos de reversa sin ver la cinta\n", MAX_REVERSA);
  Serial.printf (" k%d = PWM del impulso al arrancar (0 = arranque suave)   j%d = ms del impulso\n", impulsoPwm, impulsoMs);
  Serial.printf (" q%d = sensibilidad de trabado (0 = no detectar)\n", trabadoUmbral);
  Serial.printf (" Maniobra decidida: tras %d idas y vueltas -> reversa %d, avance %d%s\n", ESCALAR, REV_FUERTE,
                 GIRAR_FUERTE, ESCALAR == 0 ? " [DESACTIVADA]" : "");
  Serial.printf (" Direccion %s | Sensores %s\n", DIRECCION_INVERTIDA ? "INVERTIDA" : "normal",
                 SENSORES_INVERTIDOS ? "INTERCAMBIADOS" : "normales");
  Serial.printf (" Conductor: %s | PWM %d | %s\n", usarPredictivo ? "PREDICTIVO" : "REGLA",
                 velocidad, calibrado ? "calibrado" : "SIN CALIBRAR (escribe u)");
}

void pedirInicio() {
  if (andando || esperando) return;
  if (!calibrado) Serial.println(">> OJO: sin calibrar, se usan valores por defecto. Mejor escribe u primero.");
  esperando = true; tArranque = millis();
  Serial.printf(">> Arranca en %lu s con el conductor %s (PWM %d)...\n", ESPERA_ARRANQUE_MS / 1000,
                usarPredictivo ? "PREDICTIVO" : "REGLA", velocidad);
}

// ------------------------- Seguir aunque se reinicie -------------------------
// Si el ESP32 se reinicia en plena corrida, al arrancar vuelve a correr solo (autoReanudar, orden z),
// hasta MAX_REANUDACIONES veces por corrida. En la memoria RTC (sobrevive a algunos reinicios) se guarda
// el último lado donde vio la cinta y si estaba el registro activo, para seguir igual.
RTC_NOINIT_ATTR uint32_t rtcMagia;
RTC_NOINIT_ATTR int rtcLado;
RTC_NOINIT_ATTR int rtcRegistro;
const uint32_t MAGIA = 0xCA770A51;
const int MAX_REANUDACIONES = 10;
bool reanudando = false;                 // (autoReanudar está declarado más arriba)

void empezar() {
  esperando = false; andando = true;
  float l, r; leerSensores(l, r);
  perc.reiniciar(l, r); pred.reiniciar();
  if (reanudando && rtcMagia == MAGIA && (rtcLado == 1 || rtcLado == -1)) {
    pred.lado = rtcLado; perc.lado = rtcLado;      // recuerda de qué lado iba la cinta
  }
  reanudando = false;
  accion = ACCION_INICIAL; pasos = 0; pasosReversa = 0; maniobras = 0; reiniciarTrabado();
  tInicio = millis(); tSinLinea = 0; proxima = millis();
  digitalWrite(LED, HIGH);
  prefs.putBool("corriendo", true);     // si se reinicia en plena corrida, se avisa al arrancar
  if (registro) Serial.println("t_ms,izq,der,error,perdida,accion,modo");
}

void terminar(const char* motivo) {
  parar();
  digitalWrite(LED, LOW);
  prefs.putBool("corriendo", false);
  prefs.putInt("reanud", 0);
  if (!andando && !esperando) return;
  andando = false; esperando = false;
  float seg = (millis() - tInicio) / 1000.0;
  Serial.printf("\n>> PARADO: %s\n   %.1f s, %ld pasos, %.0f %% en reversa, %ld maniobras, %ld veces trabado\n", motivo,
                seg, pasos, pasos ? 100.0 * pasosReversa / pasos : 0.0, maniobras, trabados);
}

void pasoDeControl() {
  float l, r; leerSensores(l, r);
  if (pasos > 0) perc.actualizar(l, r, accion);
  Modo antes = pred.modo;
  accion = usarPredictivo ? pred.paso(perc) : conductorRegla(perc);
  ejecutar(accion);
  if (detectarTrabado(accionDir(accion), perc.l > 0.9 && perc.r > 0.9)) {
    // si se vuelve a trabar enseguida viendo la cinta (las lecturas sí dicen algo), impulso fuerte.
    // Sin ver la cinta las lecturas son 0 aunque se mueva: ahí solo el impulso normal.
    static unsigned long tTrabAnt = 0;
    bool fuerte = !perc.perdida && tTrabAnt && millis() - tTrabAnt < 1500;
    tTrabAnt = millis();
    darImpulso(fuerte); trabados++;
    if (registro) Serial.println(fuerte ? "# TRABADO otra vez: impulso FUERTE" : "# TRABADO: otro impulso");
  }
  rtcLado = pred.lado; rtcRegistro = registro; rtcMagia = MAGIA;   // para seguir si se reinicia
  pasos++;
  if (accionDir(accion) < 0) pasosReversa++;
  if (usarPredictivo && pred.modo == REVERSA && antes != REVERSA) maniobras++;
  if (registro)
    Serial.printf("%lu,%.2f,%.2f,%+.2f,%d,%s,%s\n", millis() - tInicio, perc.l, perc.r, perc.e, perc.perdida,
                  NOMBRE_ACCION[accion], usarPredictivo ? NOMBRE_MODO[pred.modo] : "regla");
  // seguridad
  if (perc.perdida) {
    if (tSinLinea == 0) tSinLinea = millis();
    else if (millis() - tSinLinea > SIN_LINEA_MS) terminar("demasiado tiempo sin ver la cinta");
  } else tSinLinea = 0;
  if (andando && millis() - tInicio > TIEMPO_MAX_MS) terminar("se acabo el tiempo maximo");
}

// ------------------------- Modo de prueba (lo usa la PC para comparar con Python) ------------
// "X,R"         -> reinicia (lado 1, conductor nuevo); la próxima lectura es la primera
// "X,<l>,<r>"   -> procesa esa lectura (0..1) y responde "A,<accion>,<modo>". No mueve motores.
bool primeraPrueba = true; int accionPrueba = ACCION_INICIAL;
void pruebaLectura(const String& s) {
  if (s == "X,R") { pred.reiniciar(); primeraPrueba = true; accionPrueba = ACCION_INICIAL; Serial.println("A,R"); return; }
  int c1 = s.indexOf(','), c2 = s.indexOf(',', c1 + 1);
  float l = s.substring(c1 + 1, c2).toFloat(), r = s.substring(c2 + 1).toFloat();
  if (primeraPrueba) { perc.reiniciar(l, r); primeraPrueba = false; }
  else perc.actualizar(l, r, accionPrueba);
  accionPrueba = pred.paso(perc);
  Serial.printf("A,%d,%s\n", accionPrueba, NOMBRE_MODO[pred.modo]);
}

// ------------------------- Prueba de dirección -------------------------
void probarDireccion() {
  parar();
  Serial.println(">> PRUEBA DE DIRECCION (sin avanzar). Mira las ruedas delanteras desde ATRAS del carro:");
  Serial.println("   en 1 s: IZQUIERDA");
  esperarMs(1000); direccion(1); esperarMs(1000); direccion(0);
  Serial.println("   en 1 s: DERECHA");
  esperarMs(1000); direccion(-1); esperarMs(1000); direccion(0);
  Serial.println("   Si giraron al reves, escribe x. Listo.");
}

// ------------------------- Diagnóstico de reinicios -------------------------
// Orden d (todas las etapas) o d0..d3 (una sola). Cada etapa dura 30 s y manda un latido "D,<etapa>,<s>"
// cada medio segundo. La etapa se guarda en la memoria: si el ESP32 se reinicia, al arrancar dice en
// qué etapa iba. ¡Con el carro LEVANTADO (ruedas en el aire) para las etapas con motores!
//   0 quieto (motores apagados)  1 solo dirección  2 solo tracción (adelante/atrás)  3 todo junto
const char* ETAPAS[] = {"quieto", "direccion", "traccion", "todo"};
const unsigned long DIAG_ETAPA_MS = 30000;
int diagEtapa = -1, diagHasta = 3, diagFase = 0;
unsigned long tDiag = 0, tDiagPaso = 0, tDiagLatido = 0;

void diagEtapaNueva(int e) {
  diagEtapa = e; tDiag = millis(); tDiagPaso = millis(); diagFase = 0;
  parar();
  prefs.putInt("diagE", e);
  Serial.printf("\n>> DIAGNOSTICO etapa %d: %s (30 s)\n", e, ETAPAS[e]);
}
void diagIniciar(int desde, int hasta) {
  if (andando) terminar("diagnostico");
  diagHasta = hasta;
  Serial.println(">> DIAGNOSTICO DE REINICIOS. Si hay etapas con motores, el carro debe estar LEVANTADO.");
  diagEtapaNueva(desde);
}
void diagTerminar(const char* motivo) {
  if (diagEtapa < 0) return;
  parar(); prefs.remove("diagE"); diagEtapa = -1;
  Serial.printf(">> DIAGNOSTICO terminado (%s) SIN reinicios.\n", motivo);
}
void diagLoop() {
  if (diagEtapa < 0) return;
  unsigned long ahora = millis();
  if (ahora - tDiagLatido >= 500) { tDiagLatido = ahora; Serial.printf("D,%s,%lu\n", ETAPAS[diagEtapa], (ahora - tDiag) / 1000); }
  if (ahora - tDiag >= DIAG_ETAPA_MS) {
    if (diagEtapa < diagHasta) diagEtapaNueva(diagEtapa + 1); else diagTerminar("completo");
    return;
  }
  if (ahora - tDiagPaso < 400) return;      // cada 0,4 s cambia el movimiento
  tDiagPaso = ahora; diagFase = (diagFase + 1) % 4;
  int giro = 0, dir = 0;
  if (diagEtapa == 1 || diagEtapa == 3) giro = diagFase == 0 ? 1 : (diagFase == 2 ? -1 : 0);
  if (diagEtapa == 2 || diagEtapa == 3) dir  = diagFase == 0 ? 1 : (diagFase == 2 ? -1 : 0);
  direccion(giro); traccion(dir);
}

const char* nombreRazon(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "ENCENDIDO / pin EN (se fue la corriente o hubo ruido en EN)";
    case ESP_RST_BROWNOUT: return "VOLTAJE BAJO (brownout)";
    case ESP_RST_PANIC:    return "error del programa (panic)";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "programa trabado (watchdog)";
    case ESP_RST_SW:       return "reinicio por software (por ejemplo al cargar el programa)";
    case ESP_RST_EXT:      return "pin externo";
    default:               return "otro";
  }
}

// ------------------------- Órdenes -------------------------
String entrada = "";
void procesarOrden(String s) {
  s.trim();
  if (s.startsWith("X,")) { pruebaLectura(s); return; }
  if (s.length() > 1 && (s[0] == 'k' || s[0] == 'j' || s[0] == 'q') && isDigit(s[1])) {   // impulso y trabado
    int n = s.substring(1).toInt();
    if (s[0] == 'k') { impulsoPwm = constrain(n, 0, 255); prefs.putInt("impPwm", impulsoPwm); }
    if (s[0] == 'j') { impulsoMs = constrain(n, 10, 300); prefs.putInt("impMs", impulsoMs); }
    if (s[0] == 'q') { trabadoUmbral = constrain(n, 0, 200); prefs.putInt("trab", trabadoUmbral); }
    Serial.printf(">> impulso: PWM %d durante %d ms%s | trabado: %d%s (guardado)\n", impulsoPwm, impulsoMs,
                  impulsoPwm == 0 ? " (arranque suave)" : "", trabadoUmbral, trabadoUmbral == 0 ? " (desactivado)" : "");
    return;
  }
  if (s.length() > 1 && s[0] == 'r' && isDigit(s[1])) {
    MAX_REVERSA = constrain(s.substring(1).toInt(), 5, 80); prefs.putInt("maxRev", MAX_REVERSA);
    Serial.printf(">> reversa ciega maxima: %d pasos (guardado)\n", MAX_REVERSA);
    return;
  }
  if (s.length() > 1 && (s[0] == 'e' || s[0] == 'a' || s[0] == 'b') && isDigit(s[1])) {   // maniobra decidida
    int n = constrain(s.substring(1).toInt(), 0, 40);
    if (s[0] == 'e') { ESCALAR = n; prefs.putInt("escalar", n); }
    if (s[0] == 'b') { REV_FUERTE = n; prefs.putInt("revF", n); }
    if (s[0] == 'a') { GIRAR_FUERTE = n; prefs.putInt("girF", n); }
    Serial.printf(">> maniobra decidida: tras %d idas y vueltas sin avanzar, reversa %d pasos y avance %d pasos%s (guardado)\n",
                  ESCALAR, REV_FUERTE, GIRAR_FUERTE, ESCALAR == 0 ? " [DESACTIVADA]" : "");
    return;
  }
  if (s == "o1" || s == "o2") {           // círculo con la dirección al tope, para medir cuánto gira
    if (andando) terminar("circulo");
    int lado = s == "o1" ? 1 : -1;
    Serial.printf(">> CIRCULO a la %s durante 6 s (con golpe %d %% y sosten %d %%). Marca y mide el diametro.\n",
                  lado > 0 ? "IZQUIERDA" : "DERECHA", golpeDireccion, lado > 0 ? fuerzaDireccion : fuerzaSostenDerecha());
    esperarMs(1500);
    direccion(lado); esperarMs(200); traccion(1);
    unsigned long t0 = millis();
    while (millis() - t0 < 6000) {        // BOOT para cortarlo antes
      actualizarMotores(); delay(5);
      if (digitalRead(PIN_BOTON) == LOW) break;
    }
    parar();
    Serial.println(">> listo. Repite con el otro lado (o1 izquierda, o2 derecha) y compara los diametros.");
    return;
  }
  if (s.length() > 1 && (s[0] == 'n' || s[0] == 'h') && isDigit(s[1])) {
    int n = s.substring(1).toInt();
    if (s[0] == 'n') { fuerzaDerecha = n == 0 ? 0 : constrain(n, 30, 100); prefs.putInt("fuerzaD", fuerzaDerecha);
                       Serial.printf(">> fuerza al sostener a la DERECHA: %d %%%s (guardado)\n", fuerzaSostenDerecha(),
                                     fuerzaDerecha == 0 ? " (la misma que f)" : ""); }
    else { extraGiro = constrain(n, 0, 100); prefs.putInt("hGiro", extraGiro);
           Serial.printf(">> PWM extra con las ruedas giradas: +%d (guardado)\n", extraGiro); }
    return;
  }
  if (s.length() > 1 && s[0] == 'g' && isDigit(s[1])) {
    golpeDireccion = constrain(s.substring(1).toInt(), 30, 100); prefs.putInt("golpe", golpeDireccion);
    Serial.printf(">> golpe de la direccion: %d %% (guardado)\n", golpeDireccion);
    return;
  }
  if (s.length() > 1 && (s[0] == 'f' || s[0] == 'w') && isDigit(s[1])) {   // ajustes con número
    int n = s.substring(1).toInt();
    if (s[0] == 'f') { fuerzaDireccion = constrain(n, 30, 100); prefs.putInt("fuerza", fuerzaDireccion);
                       Serial.printf(">> fuerza de la direccion al sostener: %d %% (guardado)\n", fuerzaDireccion); }
    else { VOLTEAR = constrain(n, 0, 60); prefs.putInt("voltear", VOLTEAR);
           Serial.printf(">> cambiar de lado a los %d pasos de reversa sin ver la cinta%s (guardado)\n", VOLTEAR,
                         VOLTEAR == 0 ? " (desactivado)" : ""); }
    return;
  }
  if (s[0] == 'd' && (s.length() == 1 || (s.length() == 2 && s[1] >= '0' && s[1] <= '3'))) {
    if (s.length() == 1) diagIniciar(0, 3); else diagIniciar(s[1] - '0', s[1] - '0');
    return;
  }
  if (s.length() != 1) { if (s.length()) Serial.println(">> orden no valida (m = menu)"); return; }
  char c = s[0];
  if (c == 'i') { prefs.putInt("reanud", 0); pedirInicio(); }
  else if (c == 'p') { diagTerminar("se pidio parar"); terminar("se pidio parar"); }
  else if (c == 'z') { autoReanudar = !autoReanudar; prefs.putBool("auto", autoReanudar);
                       Serial.printf(">> seguir solo si se reinicia en plena corrida: %s (guardado)\n", autoReanudar ? "SI" : "NO"); }
  else if (c == 'u') { if (andando) terminar("calibracion"); calibrar(); }
  else if (c == 'v') { verSensores = !verSensores; Serial.println(verSensores ? ">> viendo sensores" : ">> listo"); }
  else if (c == 'c') { if (!andando) { usarPredictivo = !usarPredictivo;
                         Serial.printf(">> conductor: %s\n", usarPredictivo ? "PREDICTIVO" : "REGLA"); } }
  else if (c == 'l') { registro = !registro; Serial.println(registro ? ">> registro paso a paso ACTIVADO" : ">> registro apagado"); }
  else if (c == '+') { velocidad = min(255, velocidad + 10); velocidadReversa = velocidad; prefs.putInt("vel", velocidad);
                       Serial.printf(">> PWM %d (guardado)\n", velocidad); }
  else if (c == '-') { velocidad = max(0, velocidad - 10); velocidadReversa = velocidad; prefs.putInt("vel", velocidad);
                       Serial.printf(">> PWM %d (guardado)\n", velocidad); }
  else if (c == 'm') menu();
  else if (c == 't') { if (!andando) probarDireccion(); }
  else if (c == 'x') { if (!andando) { DIRECCION_INVERTIDA = !DIRECCION_INVERTIDA; prefs.putBool("dirInv", DIRECCION_INVERTIDA);
                         Serial.printf(">> direccion %s (guardado). Prueba con t.\n", DIRECCION_INVERTIDA ? "INVERTIDA" : "normal"); } }
  else if (c == 'y') { if (!andando) { SENSORES_INVERTIDOS = !SENSORES_INVERTIDOS; prefs.putBool("senInv", SENSORES_INVERTIDOS);
                         Serial.printf(">> sensores %s (guardado). Prueba con v.\n", SENSORES_INVERTIDOS ? "INTERCAMBIADOS" : "normales"); } }
  else Serial.println(">> orden no valida (m = menu)");
}

void leerOrdenes() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (entrada.length()) { procesarOrden(entrada); entrada = ""; } }
    else if (entrada.length() < 40) entrada += c;
  }
}

// botón BOOT con antirrebote
bool botonAntes = HIGH; unsigned long tBoton = 0;
void revisarBoton() {
  bool b = digitalRead(PIN_BOTON);
  if (b != botonAntes && millis() - tBoton > 50) {
    tBoton = millis(); botonAntes = b;
    if (b == LOW) { if (andando || esperando) terminar("boton"); else pedirInicio(); }
  }
}

// ------------------------- setup / loop -------------------------
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  pinMode(AIN1, OUTPUT); pinMode(AIN2, OUTPUT); pinMode(PWMA, OUTPUT);
  pinMode(BIN1, OUTPUT); pinMode(BIN2, OUTPUT); pinMode(PWMB, OUTPUT);
  pinMode(STBY, OUTPUT); digitalWrite(STBY, HIGH);
  pinMode(PIN_BOTON, INPUT_PULLUP); pinMode(LED, OUTPUT);
  parar();
  prefs.begin("carrito", false);
  // Versión de los ajustes de la maniobra: si el programa trae parámetros nuevos (optimizados),
  // se borran los que se guardaron con las órdenes w, r, e, b, a para que se usen los nuevos.
  // La calibración, los sensores, la dirección, la fuerza y el impulso se conservan.
  const int VERSION_AJUSTES = 4;
  if (prefs.getInt("ver", 0) != VERSION_AJUSTES) {
    prefs.remove("voltear"); prefs.remove("maxRev"); prefs.remove("escalar"); prefs.remove("revF"); prefs.remove("girF");
    prefs.putInt("ver", VERSION_AJUSTES);
  }
  DIRECCION_INVERTIDA = prefs.getBool("dirInv", false);
  SENSORES_INVERTIDOS = prefs.getBool("senInv", false);
  fuerzaDireccion = prefs.getInt("fuerza", fuerzaDireccion);
  golpeDireccion = prefs.getInt("golpe", golpeDireccion);
  fuerzaDerecha = prefs.getInt("fuerzaD", fuerzaDerecha);
  extraGiro = prefs.getInt("hGiro", extraGiro);
  velocidad = velocidadReversa = prefs.getInt("vel", velocidad);
  VOLTEAR = prefs.getInt("voltear", VOLTEAR);
  ESCALAR = prefs.getInt("escalar", ESCALAR);
  MAX_REVERSA = prefs.getInt("maxRev", MAX_REVERSA);
  impulsoPwm = prefs.getInt("impPwm", impulsoPwm);
  impulsoMs = prefs.getInt("impMs", impulsoMs);
  trabadoUmbral = prefs.getInt("trab", trabadoUmbral);
  REV_FUERTE = prefs.getInt("revF", REV_FUERTE);
  GIRAR_FUERTE = prefs.getInt("girF", GIRAR_FUERTE);
  autoReanudar = prefs.getBool("auto", true);
  esp_reset_reason_t razon = esp_reset_reason();
  Serial.printf("\n# Arranque. Motivo del reinicio: %s (codigo %d)\n", nombreRazon(razon), (int)razon);
  int etapaDiag = prefs.getInt("diagE", -1);
  if (etapaDiag >= 0 && etapaDiag <= 3) {
    prefs.remove("diagE");
    Serial.printf("!!! SE REINICIO DURANTE EL DIAGNOSTICO, en la etapa %d '%s' !!!\n", etapaDiag, ETAPAS[etapaDiag]);
  }
  if (prefs.getBool("corriendo", false)) {
    int n = prefs.getInt("reanud", 0) + 1;
    Serial.printf("!!! El ESP32 se REINICIO EN PLENA CORRIDA (vez %d) !!!\n", n);
    if (autoReanudar && n <= MAX_REANUDACIONES && razon != ESP_RST_SW) {
      prefs.putInt("reanud", n);
      reanudando = true; esperando = true;
      tArranque = millis() - (ESPERA_ARRANQUE_MS - 300);          // sigue en 0,3 s
      if (rtcMagia == MAGIA) registro = rtcRegistro;
      Serial.println(">> SIGUE SOLO en 0,3 s (z para desactivar esto; p o BOOT para parar)");
    } else {
      prefs.putBool("corriendo", false); prefs.putInt("reanud", 0);
      Serial.println(">> No sigue solo (desactivado, demasiados reinicios o fue una carga del programa).");
    }
  }
  if (prefs.getBool("ok", false)) {
    blancoI = prefs.getFloat("bI", blancoI); cintaI = prefs.getFloat("cI", cintaI);
    blancoD = prefs.getFloat("bD", blancoD); cintaD = prefs.getFloat("cD", cintaD); calibrado = true;
  }
  pred.reiniciar();
  delay(300);
  menu();
}

void loop() {
  actualizarMotores();
  diagLoop();
  leerOrdenes();
  revisarBoton();
  unsigned long ahora = millis();
  if (esperando && ahora - tArranque >= ESPERA_ARRANQUE_MS) empezar();
  if (andando && (long)(ahora - proxima) >= 0) {
    proxima += PERIODO_MS;
    if ((long)(ahora - proxima) > (long)PERIODO_MS) proxima = ahora + PERIODO_MS;   // si se atrasó
    pasoDeControl();
  }
  if (verSensores && !andando && ahora - tVer > 200) {
    tVer = ahora;
    float l, r; leerSensores(l, r);
    int c32 = leerCrudo(PIN_IR_IZQ), c35 = leerCrudo(PIN_IR_DER);
    int crudoIzq = SENSORES_INVERTIDOS ? c35 : c32;     // izquierda/derecha del CARRO
    int crudoDer = SENSORES_INVERTIDOS ? c32 : c35;
    Serial.printf("IZQ del carro: crudo %4d -> %.2f | DER del carro: crudo %4d -> %.2f | error %+.2f%s%s\n",
                  crudoIzq, l, crudoDer, r, l - r, (l < 0.1 && r < 0.1) ? "  CINTA PERDIDA" : "",
                  SENSORES_INVERTIDOS ? "  (sensores intercambiados)" : "");
  }
}
