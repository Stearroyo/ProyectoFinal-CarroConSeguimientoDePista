// =====================================================================
//  DETECCION DE COLOR + INFRARROJOS + I2C  -  Avance 4  -  MT7003
//  ESP32-WROOM-32 + sensor de color TCS3200 + 2 sensores TCRT5000
//
//  COMO SE USA (en el monitor serie a 115200):
//    c = calibrar paso a paso
//    t = ver la tabla de calibracion que esta usando ahorita
//    0 = poner los contadores en 0
//    d = mostrar / ocultar los numeros R G B (para revisar)
//    i = mostrar / ocultar lo que ven los infrarrojos
//    u = calibrar los infrarrojos (blanco y cinta)
//
//  PARA GUARDAR LA CALIBRACION:
//    1. escribir c y seguir los pasos
//    2. al final se imprime una tabla -> copiarla
//    3. pegarla abajo en la seccion "PEGAR AQUI" (reemplazando la vieja)
//    4. volver a subir el codigo. listo, ya queda guardada en el esp
//
//  I2C: la raspberry es el maestro, el esp32 es esclavo en la direccion 0x08
// =====================================================================

#include <Wire.h>

// ---------------------------------------------------------------------
//  PINES

const int PIN_S0  = 25;   // escala de frecuencia
const int PIN_S1  = 26;
const int PIN_S2  = 27;   // seleccion de filtro (rojo, verde, azul)
const int PIN_S3  = 33;
const int PIN_OUT = 34;   // salida del sensor (solo entrada)

const int PIN_SDA = 21;   // I2C datos
const int PIN_SCL = 22;   // I2C reloj
const uint8_t DIR_ESP = 0x08;   // direccion del esp32 en el bus I2C

// infrarrojos TCRT5000 (colector del fototransistor, con su resistencia de 10k)
// los dos son pines del ADC1, que leen voltaje analogico
const int PIN_IR_IZQ = 32;
const int PIN_IR_DER = 35;

// ---------------------------------------------------------------------
//  ******************  PEGAR AQUI LA CALIBRACION  ******************
//  (es lo que imprime el comando c al final, se reemplaza todo el bloque)
//  numeros = promedio de R, G, B en Hz sobre cada color
//  NO cambiar el orden: 0=negro 1=blanco 2=rojo 3=verde 4=azul
//  (la raspberry recibe el color con ese numero)
// ---------------------------------------------------------------------
struct ColorRef {
  const char* nombre;
  float r, g, b;
};

ColorRef refs[] = {
  {"NEGRO",   1264,  1021,  1099},
  {"BLANCO",  5094,  3993,  4176},
  {"ROJO",    3729,  1408,  1627},
  {"VERDE",   2133,  1834,  1664},
  {"AZUL",    1886,  1587,  2056}
};
// ------------------  FIN DE LA PARTE PARA PEGAR  -------------------

const int N_REFS   = 5;
const int I_NEGRO  = 0;
const int I_BLANCO = 1;
const int I_ROJO   = 2;
const int I_VERDE  = 3;
const int I_AZUL   = 4;

// cuanto pesa el brillo al comparar colores (ademas del tono).
// con el separador puesto la distancia al papel no cambia, entonces el brillo
// es confiable y ayuda a separar negro, verde y azul (que tienen tonos parecidos)
const float PESO_BRILLO = 0.25;

// cuantas lecturas iguales seguidas hacen falta para aceptar un color
// (con 4 no se cuentan segmentos falsos mientras se mueve la hoja.
//  si en el carro va muy rapido y se brinca segmentos, bajarlo a 3)
const int LECTURAS_IGUALES = 4;

// filtro de estabilidad: en esas lecturas, R G y B no pueden cambiar
// mas de este porcentaje (0.03 = 3%). sobre una hoja las lecturas casi no
// cambian, pero en el borde entre dos colores si, entonces asi no se aceptan
// los colores falsos de la transicion (ej. azul->rojo pasaba por NEGRO)
const float TOLERANCIA = 0.03;

bool modoDetalle = false;   // con 'd' se muestran los numeros R G B
bool modoIR = false;        // con 'i' se muestra lo que ven los infrarrojos

// =====================================================================
//  INFRARROJOS (seguimiento de pista)
//
//  van al frente, uno a cada lado de la cinta. con el carro centrado
//  los dos ven piso; si uno ve la cinta, el carro se corrio hacia el
//  otro lado y hay que girar hacia ese sensor.

// sobre blanco el fototransistor recibe mucha luz IR y conduce: voltaje bajo.
// sobre la cinta negra casi no recibe: voltaje alto.
// analogRead da de 0 a 4095.
//
// cada sensor tiene dos rangos:
//   lectura <= pisoMax   -> piso
//   lectura >= cintaMin  -> cinta
//   en medio (zona gris) -> se queda como estaba, asi no tiembla en el borde
//
// se calibran solos con el comando 'u'. para que no se pierdan al apagar,
// copiar los numeros que imprime y pegarlos aqui
int pisoMaxIzq  = 1404;
int cintaMinIzq = 2749;
int pisoMaxDer  = 1111;
int cintaMinDer = 2207;

// lo que hay que hacer segun los IR (lo van a usar los motores despues)
const int RECTO     = 0;
const int GIRAR_IZQ = 1;
const int GIRAR_DER = 2;
const int CRUCE     = 3;   // los dos ven cinta: cruce o bifurcacion

const char* NOMBRE_CORRECCION[] = {"RECTO", "GIRAR IZQ", "GIRAR DER", "CRUCE"};

int correccion = RECTO;
int ultimoLado = 0;   // -1 izquierda, 1 derecha: donde se vio la cinta por ultima vez

int valorIzq = 0;   // ultima lectura analogica de cada IR
int valorDer = 0;
bool izq = false;   // true = ese sensor esta sobre la cinta
bool der = false;

// promedio de varias lecturas para quitar ruido
int leerPromedio(int pin, int veces) {
  long suma = 0;
  for (int i = 0; i < veces; i++) suma += analogRead(pin);
  return suma / veces;
}

// decide si esta en cinta segun los rangos. en la zona gris no cambia
bool enCinta(int valor, int pisoMax, int cintaMin, bool antes) {
  if (valor >= cintaMin) return true;
  if (valor <= pisoMax)  return false;
  return antes;
}

// lee los dos IR y decide la correccion
void leerIR() {
  valorIzq = leerPromedio(PIN_IR_IZQ, 4);
  valorDer = leerPromedio(PIN_IR_DER, 4);
  izq = enCinta(valorIzq, pisoMaxIzq, cintaMinIzq, izq);
  der = enCinta(valorDer, pisoMaxDer, cintaMinDer, der);

  if (izq && der) {
    correccion = CRUCE;
  } else if (izq) {
    correccion = GIRAR_IZQ;   // la cinta quedo a la izquierda
    ultimoLado = -1;
  } else if (der) {
    correccion = GIRAR_DER;
    ultimoLado = 1;
  } else {
    correccion = RECTO;
  }
}

// =====================================================================
//  MEDICION DEL SENSOR

// contador de pulsos, lo suma la interrupcion (volatile porque cambia "por fuera")
volatile uint32_t pulsos = 0;

// INTERRUPCION: cada flanco de subida en OUT suma 1
void IRAM_ATTR isrPulso() {
  pulsos++;
}

// pone el filtro y devuelve la frecuencia en Hz
// (mide cuanto tardan 20 pulsos, es mas preciso que contarlos en un tiempo fijo)
// filtros: S2=L S3=L rojo | S2=H S3=H verde | S2=L S3=H azul
float leerFiltro(int s2, int s3) {
  digitalWrite(PIN_S2, s2);
  digitalWrite(PIN_S3, s3);
  delay(1);   // que el sensor se acomode al filtro

  // esperar el primer pulso para empezar justo al inicio de uno
  uint32_t p0 = pulsos;
  unsigned long t0 = micros();
  while (pulsos == p0) {
    if (micros() - t0 > 50000) return 0;   // 50ms sin pulsos = sensor desconectado
  }

  // medir cuanto tardan 20 pulsos
  p0 = pulsos;
  t0 = micros();
  while (pulsos - p0 < 20) {
    if (micros() - t0 > 50000) break;
  }
  unsigned long dt = micros() - t0;
  uint32_t n = pulsos - p0;
  if (n == 0 || dt == 0) return 0;
  return n * 1000000.0 / dt;   // pulsos / segundos
}

// lee los 3 filtros de una vez
void leerRGB(float &r, float &g, float &b) {
  r = leerFiltro(LOW, LOW);
  g = leerFiltro(HIGH, HIGH);
  b = leerFiltro(LOW, HIGH);
}

// =====================================================================
//  CLASIFICACION DEL COLOR
// pasa de Hz a proporciones (que % es rojo, verde, azul) y brillo.
// se divide entre el blanco primero (balance de blancos)
void caracteristicas(float r, float g, float b,
                     float &pr, float &pg, float &pb, float &brillo) {
  float rn = r / refs[I_BLANCO].r;
  float gn = g / refs[I_BLANCO].g;
  float bn = b / refs[I_BLANCO].b;
  float suma = rn + gn + bn;
  if (suma <= 0) {
    pr = pg = pb = 0;
    brillo = 0;
    return;
  }
  pr = rn / suma;
  pg = gn / suma;
  pb = bn / suma;
  brillo = suma / 3.0;   // blanco = 1
}

// que tan diferentes son dos colores (entre mas pequeño, mas parecidos)
// compara el tono (proporciones) y tambien el brillo, con PESO_BRILLO
float distancia(float r1, float g1, float b1, float r2, float g2, float b2) {
  float p1r, p1g, p1b, br1, p2r, p2g, p2b, br2;
  caracteristicas(r1, g1, b1, p1r, p1g, p1b, br1);
  caracteristicas(r2, g2, b2, p2r, p2g, p2b, br2);
  return (p1r - p2r) * (p1r - p2r)
       + (p1g - p2g) * (p1g - p2g)
       + (p1b - p2b) * (p1b - p2b)
       + PESO_BRILLO * PESO_BRILLO * (br1 - br2) * (br1 - br2);
}

float brilloActual = 0;
int colorEstable = -1;   // color confirmado. va aqui arriba porque clasificar() lo usa

// devuelve el numero del color (0..4)
// busca el color de la tabla mas parecido (tono + brillo).
// blanco y negro tienen el mismo tono, pero el brillo los separa solo
int clasificar(float r, float g, float b) {
  float pr, pg, pb, br;
  caracteristicas(r, g, b, pr, pg, pb, br);
  brilloActual = br;

  int mejor = I_NEGRO;
  float menor = 1e12;
  for (int i = 0; i < N_REFS; i++) {
    float d = distancia(r, g, b, refs[i].r, refs[i].g, refs[i].b);
    // histeresis: si este es el color que ya tenemos, le damos ventaja
    // (asi no salta entre AZUL y NEGRO cuando estan muy parecidos)
    if (i == colorEstable) d = d * 0.6;
    if (d < menor) {
      menor = d;
      mejor = i;
    }
  }
  return mejor;
}

// =====================================================================
//  CONTADORES
int colorAnterior = -1;          // lectura pasada
int iguales = 0;                 // cuantas lecturas seguidas han salido igual
float refR = 0, refG = 0, refB = 0;   // primera lectura del color candidato (para el filtro de estabilidad)
int colorEstableAnterior = -1;   // para saber cuando entramos a un color nuevo
uint8_t cuentaRojo = 0;
uint8_t cuentaVerde = 0;
uint8_t cuentaAzul = 0;

void reiniciarContadores() {
  cuentaRojo = 0;
  cuentaVerde = 0;
  cuentaAzul = 0;
}

// =====================================================================
//  I2C (esclavo)
// paquete de 5 bytes: [color] [rojos] [verdes] [azules] [checksum]
// color: 0..4 (o 255 si todavia no hay). checksum = XOR de los primeros 4
const int N_BYTES = 5;
uint8_t paquete[N_BYTES] = {255, 0, 0, 0, 255};
portMUX_TYPE candado = portMUX_INITIALIZER_UNLOCKED;   // para no leer el paquete a medias

// Comandos recibidos desde la Raspberry Pi
const uint8_t CMD_REINICIAR      = 0x01;
const uint8_t CMD_START            = 0x10;
const uint8_t CMD_STOP             = 0x11;

// Acciones ordenadas por la Raspberry segun la asociacion color -> accion
const uint8_t CMD_FRENAR           = 0x20;
const uint8_t CMD_RETROCEDER       = 0x21;
const uint8_t CMD_CAMBIAR_VELOCIDAD = 0x22;

volatile bool hayComando = false;
volatile uint8_t comandoRecibido = 0;

// Por ahora este estado solo sirve para comprobar START/STOP.
// En el siguiente paso se usara para habilitar o detener los motores.
bool carroActivo = false;

void armarPaquete() {
  uint8_t nuevo[N_BYTES];

  // Cuando el carro esta detenido no reportamos un color activo.
  // Los contadores se conservan y la comunicacion I2C sigue funcionando.
  nuevo[0] = (carroActivo && colorEstable >= 0) ? (uint8_t)colorEstable : 255;
  nuevo[1] = cuentaRojo;
  nuevo[2] = cuentaVerde;
  nuevo[3] = cuentaAzul;
  nuevo[4] = nuevo[0] ^ nuevo[1] ^ nuevo[2] ^ nuevo[3];
  portENTER_CRITICAL(&candado);
  for (int i = 0; i < N_BYTES; i++) paquete[i] = nuevo[i];
  portEXIT_CRITICAL(&candado);
}

// se llama sola cuando la raspberry manda un comando (1 = reiniciar contadores)
void alRecibir(int cantidad) {
  while (Wire.available()) {
    comandoRecibido = Wire.read();
    hayComando = true;
  }
}

// se llama sola cuando la raspberry pide los datos
void alPedir() {
  uint8_t copia[N_BYTES];
  portENTER_CRITICAL(&candado);
  for (int i = 0; i < N_BYTES; i++) copia[i] = paquete[i];
  portEXIT_CRITICAL(&candado);
  Wire.write(copia, N_BYTES);
}

// =====================================================================
//  MONITOR SERIE: mensajes y comandos

void lineaSeparadora() {
  Serial.println("--------------------------------------------------");
}

void imprimirMenu() {
  Serial.println();
  Serial.println("==================================================");
  Serial.println("   DEMO DETECCION DE COLOR  (TCS3200 + ESP32)");
  Serial.println("==================================================");
  Serial.println(" Comandos (escribir arriba y presionar Enter):");
  Serial.println("   c = calibrar paso a paso");
  Serial.println("   t = ver tabla de calibracion");
  Serial.println("   0 = contadores en 0");
  Serial.println("   d = mostrar/ocultar numeros R G B");
  Serial.println("   i = mostrar/ocultar infrarrojos");
  Serial.println("   u = calibrar infrarrojos");
  lineaSeparadora();
}

// imprime un numero con espacios a la izquierda para que las columnas queden alineadas
void imprimirAncho(float valor, int ancho) {
  char buf[12];
  snprintf(buf, sizeof(buf), "%*d", ancho, (int)(valor + 0.5));
  Serial.print(buf);
}

// imprime la tabla en el mismo formato del codigo, lista para copiar y pegar
void imprimirTabla() {
  Serial.println();
  Serial.println("======= COPIAR DESDE AQUI =======");
  Serial.println("ColorRef refs[] = {");
  for (int i = 0; i < N_REFS; i++) {
    Serial.print("  {\"");
    Serial.print(refs[i].nombre);
    Serial.print("\",");
    for (int k = (int)strlen(refs[i].nombre); k < 7; k++) Serial.print(" ");
    imprimirAncho(refs[i].r, 5);
    Serial.print(", ");
    imprimirAncho(refs[i].g, 5);
    Serial.print(", ");
    imprimirAncho(refs[i].b, 5);
    Serial.println(i < N_REFS - 1 ? "}," : "}");
  }
  Serial.println("};");
  Serial.println("======= HASTA AQUI =======");

  // revisiones para saber si la calibracion quedo bien
  bool hayProblema = false;
  for (int i = 0; i < N_REFS; i++) {
    for (int j = i + 1; j < N_REFS; j++) {
      float d = distancia(refs[i].r, refs[i].g, refs[i].b, refs[j].r, refs[j].g, refs[j].b);
      if (d < 0.001) {
        Serial.print("OJO: ");
        Serial.print(refs[i].nombre);
        Serial.print(" y ");
        Serial.print(refs[j].nombre);
        Serial.println(" se parecen mucho, se pueden confundir");
        hayProblema = true;
      }
    }
  }
  if (!hayProblema) Serial.println("Revision: todos los colores se diferencian bien");
  lineaSeparadora();
}

// espera a que la persona escriba algo y presione Enter
void esperarEnter() {
  while (Serial.available()) Serial.read();   // limpiar lo que haya quedado
  while (!Serial.available()) delay(10);       // esperar
  delay(50);
  while (Serial.available()) Serial.read();   // limpiar el enter
}

// mide un color 10 veces y guarda el promedio en la tabla
bool medirPromedio(int indice) {
  float sr = 0, sg = 0, sb = 0;
  for (int i = 0; i < 10; i++) {
    float r, g, b;
    leerRGB(r, g, b);
    if (r == 0 || g == 0 || b == 0) return false;   // el sensor no respondio
    sr += r;
    sg += g;
    sb += b;
  }
  refs[indice].r = sr / 10;
  refs[indice].g = sg / 10;
  refs[indice].b = sb / 10;
  return true;
}

// calibracion guiada: va pidiendo cada color
void calibracionGuiada() {
  // el blanco primero porque los demas se comparan contra el
  int orden[N_REFS] = {I_BLANCO, I_NEGRO, I_ROJO, I_VERDE, I_AZUL};

  Serial.println();
  Serial.println("============ CALIBRACION ============");
  Serial.println("El sensor tiene que estar a la MISMA altura que en la demo.");
  for (int k = 0; k < N_REFS; k++) {
    int i = orden[k];
    Serial.println();
    Serial.print("Paso ");
    Serial.print(k + 1);
    Serial.print(" de 5: ponga el sensor sobre ");
    Serial.println(refs[i].nombre);
    Serial.println("        y escriba s + Enter (sin mover el sensor)");
    esperarEnter();
    Serial.print("        midiendo... ");
    if (medirPromedio(i)) {
      Serial.print("listo  (R=");
      Serial.print(refs[i].r, 0);
      Serial.print(" G=");
      Serial.print(refs[i].g, 0);
      Serial.print(" B=");
      Serial.print(refs[i].b, 0);
      Serial.println(")");
    } else {
      Serial.println("ERROR: el sensor no responde, revisar cables. se deja el valor anterior");
    }
  }
  Serial.println();
  Serial.println("Calibracion terminada. Ya se esta usando.");
  Serial.println("Para que no se pierda al apagar: copie la tabla y peguela en el codigo.");
  imprimirTabla();
  reiniciarContadores();
  colorAnterior = -1;
  colorEstable = -1;
  colorEstableAnterior = -1;
  iguales = 0;
}

// calcula los rangos de un sensor con sus lecturas de blanco y negro.
// la distancia entre los dos se parte en tres: el primer tercio es piso,
// el ultimo es cinta y el del medio es la zona gris
void calcularRangos(const char* nombre, int blanco, int negro, int &pisoMax, int &cintaMin) {
  Serial.print("  ");
  Serial.print(nombre);
  Serial.print(": blanco=");
  Serial.print(blanco);
  Serial.print("  cinta=");
  Serial.print(negro);
  Serial.print("  diferencia=");
  Serial.println(negro - blanco);

  if (negro - blanco < 300) {
    // casi no distingue: no se cambian los rangos que tenia
    Serial.println("    OJO: este sensor casi no distingue blanco de cinta.");
    Serial.println("    revisar altura, alineacion, resistencias y patitas. rangos sin cambiar");
    return;
  }
  pisoMax  = blanco + (negro - blanco) / 3;
  cintaMin = blanco + 2 * (negro - blanco) / 3;
}

// calibracion guiada de los infrarrojos
void calibrarIR() {
  Serial.println();
  Serial.println("========= CALIBRACION INFRARROJOS =========");
  Serial.println("Paso 1 de 2: ponga los DOS sensores sobre BLANCO");
  Serial.println("             y escriba s + Enter (sin moverlos)");
  esperarEnter();
  int blancoIzq = leerPromedio(PIN_IR_IZQ, 50);
  int blancoDer = leerPromedio(PIN_IR_DER, 50);

  Serial.println("Paso 2 de 2: ponga los DOS sensores sobre la CINTA");
  Serial.println("             (sirve una tira atravesada) y escriba s + Enter");
  esperarEnter();
  int negroIzq = leerPromedio(PIN_IR_IZQ, 50);
  int negroDer = leerPromedio(PIN_IR_DER, 50);

  Serial.println();
  calcularRangos("IR izq", blancoIzq, negroIzq, pisoMaxIzq, cintaMinIzq);
  calcularRangos("IR der", blancoDer, negroDer, pisoMaxDer, cintaMinDer);

  Serial.println();
  Serial.println("======= COPIAR DESDE AQUI =======");
  Serial.print("int pisoMaxIzq  = "); Serial.print(pisoMaxIzq);  Serial.println(";");
  Serial.print("int cintaMinIzq = "); Serial.print(cintaMinIzq); Serial.println(";");
  Serial.print("int pisoMaxDer  = "); Serial.print(pisoMaxDer);  Serial.println(";");
  Serial.print("int cintaMinDer = "); Serial.print(cintaMinDer); Serial.println(";");
  Serial.println("======= HASTA AQUI =======");
  lineaSeparadora();
}

// revisa si escribieron un comando
void revisarSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'c' || c == 'C') {
      calibracionGuiada();
    } else if (c == 't' || c == 'T') {
      imprimirTabla();
    } else if (c == '0') {
      reiniciarContadores();
      Serial.println(">> contadores en 0");
    } else if (c == 'd' || c == 'D') {
      modoDetalle = !modoDetalle;
      Serial.println(modoDetalle ? ">> mostrando numeros R G B" : ">> numeros ocultos");
    } else if (c == 'i' || c == 'I') {
      modoIR = !modoIR;
      Serial.println(modoIR ? ">> mostrando infrarrojos" : ">> infrarrojos ocultos");
    } else if (c == 'u' || c == 'U') {
      calibrarIR();
    } else if (c == 'm' || c == 'M') {
      imprimirMenu();
    }
    // enter, espacios y otras letras se ignoran
  }
}

// imprime el estado actual en una linea ordenada
void imprimirEstado() {
  char buf[16];
  Serial.print("Color: ");
  const char* nombre = (colorEstable >= 0) ? refs[colorEstable].nombre : "?";
  snprintf(buf, sizeof(buf), "%-7s", nombre);   // relleno con espacios para que no se mueva
  Serial.print(buf);
  Serial.print(" | Rojos: ");
  Serial.print(cuentaRojo);
  Serial.print(" | Verdes: ");
  Serial.print(cuentaVerde);
  Serial.print(" | Azules: ");
  Serial.print(cuentaAzul);
  Serial.println();
}

void imprimirDetalle(float r, float g, float b) {
  Serial.print("    [R=");
  imprimirAncho(r, 5);
  Serial.print("  G=");
  imprimirAncho(g, 5);
  Serial.print("  B=");
  imprimirAncho(b, 5);
  Serial.print("  brillo=");
  Serial.print(brilloActual, 2);
  Serial.println("]");
}

void imprimirIR() {
  Serial.print("IR izq: ");
  imprimirAncho(valorIzq, 4);
  Serial.print(izq ? " CINTA" : " piso ");
  Serial.print(" | IR der: ");
  imprimirAncho(valorDer, 4);
  Serial.print(der ? " CINTA" : " piso ");
  Serial.print(" | -> ");
  Serial.println(NOMBRE_CORRECCION[correccion]);
}

// =====================================================================
//  SETUP
// =====================================================================
void setup() {
  Serial.begin(115200);

  pinMode(PIN_S0, OUTPUT);
  pinMode(PIN_S1, OUTPUT);
  pinMode(PIN_S2, OUTPUT);
  pinMode(PIN_S3, OUTPUT);
  pinMode(PIN_OUT, INPUT);

  // escala de frecuencia al 20% (S0=H, S1=L)
  digitalWrite(PIN_S0, HIGH);
  digitalWrite(PIN_S1, LOW);

  // I2C como esclavo (el (uint8_t) hace que Wire.begin sea en modo esclavo)
  Wire.onReceive(alRecibir);
  Wire.onRequest(alPedir);
  Wire.begin((uint8_t)DIR_ESP, PIN_SDA, PIN_SCL, 0);
  // en el ESP32 normal hay que dejar la primera respuesta precargada
  armarPaquete();
  Wire.slaveWrite(paquete, N_BYTES);


  delay(500);
  // interrupcion del sensor: se activa una sola vez
  attachInterrupt(digitalPinToInterrupt(PIN_OUT), isrPulso, RISING);

  imprimirMenu();
}

// =====================================================================
//  LOOP
// =====================================================================
unsigned long ultimoPrint = 0;
unsigned long ultimoPrintIR = 0;

void loop() {
  // 1) comandos recibidos desde la Raspberry Pi
  if (hayComando) {
    uint8_t cmd;

    // Copiamos el comando y limpiamos la bandera.
    // La recepcion I2C puede ocurrir de forma asincrona.
    cmd = comandoRecibido;
    hayComando = false;

    if (cmd == CMD_REINICIAR) {
      reiniciarContadores();
      Serial.println(">> la raspberry puso los contadores en 0");

    } else if (cmd == CMD_START) {
      carroActivo = true;
      Serial.println(">> START recibido: carro ACTIVO");

    } else if (cmd == CMD_STOP) {
      carroActivo = false;
      Serial.println(">> STOP recibido: carro DETENIDO");

    } else if (cmd == CMD_FRENAR) {
      if (carroActivo) {
        Serial.println(">> ACCION recibida: FRENAR");
      } else {
        Serial.println(">> FRENAR ignorado: carro detenido");
      }

    } else if (cmd == CMD_RETROCEDER) {
      if (carroActivo) {
        Serial.println(">> ACCION recibida: RETROCEDER");
      } else {
        Serial.println(">> RETROCEDER ignorado: carro detenido");
      }

    } else if (cmd == CMD_CAMBIAR_VELOCIDAD) {
      if (carroActivo) {
        Serial.println(">> ACCION recibida: CAMBIAR VELOCIDAD");
      } else {
        Serial.println(">> CAMBIAR VELOCIDAD ignorado: carro detenido");
      }

    } else {
      Serial.print(">> comando I2C desconocido: 0x");
      Serial.println(cmd, HEX);
    }
  }

  // 2) comandos del monitor serie
  revisarSerial();

  // infrarrojos: se leen siempre (carro detenido o andando) para poder probarlos
  leerIR();
  if (modoIR && millis() - ultimoPrintIR > 300) {
    imprimirIR();
    ultimoPrintIR = millis();
  }

  // 3) PAUSA OPERATIVA:
  // Si no se ha recibido START, o si se recibio STOP, no se procesan colores
  // ni se modifican los contadores. I2C y el monitor serie siguen activos.
  if (!carroActivo) {
    armarPaquete();
    delay(20);
    return;
  }

  // 4) leer y clasificar
  float r, g, b;
  leerRGB(r, g, b);
  int c = clasificar(r, g, b);

  // 5) filtro de ruido: el color se acepta si sale igual LECTURAS_IGUALES veces
  //    seguidas Y la lectura se mantiene estable (no cambia mas de TOLERANCIA)
  bool estable = (fabs(r - refR) <= TOLERANCIA * refR) &&
                 (fabs(g - refG) <= TOLERANCIA * refG) &&
                 (fabs(b - refB) <= TOLERANCIA * refB);
  if (c == colorAnterior && estable) {
    iguales++;
  } else {
    // empieza un candidato nuevo: guardamos esta lectura como referencia
    iguales = 1;
    refR = r;
    refG = g;
    refB = b;
  }
  colorAnterior = c;
  if (iguales >= LECTURAS_IGUALES) colorEstable = c;

  // 6) contar segmentos: solo cuando ENTRAMOS a un color nuevo
  bool cambioColor = false;
  if (colorEstable != colorEstableAnterior) {
    cambioColor = true;
    if (colorEstable == I_ROJO)  cuentaRojo++;
    if (colorEstable == I_VERDE) cuentaVerde++;
    if (colorEstable == I_AZUL)  cuentaAzul++;
    colorEstableAnterior = colorEstable;

    if (colorEstable == I_ROJO || colorEstable == I_VERDE || colorEstable == I_AZUL) {
      Serial.print(">>> NUEVO SEGMENTO: ");
      Serial.println(refs[colorEstable].nombre);
    }
  }

  // 7) dejar el paquete listo para la raspberry
  armarPaquete();

  // 8) imprimir: cuando cambia el color, o cada medio segundo
  if (cambioColor || millis() - ultimoPrint > 500) {
    imprimirEstado();
    if (modoDetalle) imprimirDetalle(r, g, b);
    ultimoPrint = millis();
  }
}
