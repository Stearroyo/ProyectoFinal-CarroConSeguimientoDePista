// Conductor predictivo y regla de 3 tiempos (port de conductor_predictivo.py y comun.py).
// Va en un archivo aparte para que el Arduino IDE no se confunda con los tipos.
#pragma once
#include <Arduino.h>
#include <math.h>

// ------------------------- Acciones -------------------------
// Igual que comun.py: índice = (adelante ? 0 : 3) + (giro + 1); giro 1 = izquierda, -1 = derecha
int accionIdx(int dir, int giro) { return (dir > 0 ? 0 : 3) + (giro + 1); }
int accionDir(int a)  { return a < 3 ? 1 : -1; }
int accionGiro(int a) { return (a % 3) - 1; }
const char* NOMBRE_ACCION[] = {"adelante-der", "adelante-centro", "adelante-izq",
                               "atras-der", "atras-centro", "atras-izq"};
const int ACCION_INICIAL = 1;                // adelante-centro

int signo(float x) { return x > 0 ? 1 : (x < 0 ? -1 : 0); }

// round() de Python (redondeo al par en los .5), para que los cálculos den igual que en el simulador
long redondearPy(float x) {
  double f = floor(x + 0.5);
  if ((x + 0.5) == f && ((long)f % 2 != 0)) f -= 1;
  return (long)f;
}

// ------------------------- Percepción (comun.Percepcion) -------------------------
struct Percepcion {
  float l = 0, r = 0, e = 0, e_prev = 0;
  bool perdida = false;
  int lado = 1;                              // último lado donde se vio la cinta
  int ultima = ACCION_INICIAL;

  void medir(float il, float ir) {
    l = il; r = ir;
    perdida = (il < 0.1 && ir < 0.1);
    e = il - ir;                             // e > 0: la cinta está a la izquierda
    if (!perdida && fabs(e) > 0.1) lado = e > 0 ? 1 : -1;
  }
  void reiniciar(float il, float ir) { lado = 1; ultima = ACCION_INICIAL; medir(il, ir); e_prev = e; }
  void actualizar(float il, float ir, int accionAnterior) { e_prev = e; medir(il, ir); ultima = accionAnterior; }
};

// ------------------------- Conductor predictivo (conductor_predictivo.py) -------------------------
// Parámetros en PASOS de 50 ms (1 paso adelante ~1,9 cm, atrás ~1,1 cm).
// OPTIMIZADOS el 29/11/2026 con optimizar_conductor.py: ~150.000 pistas simuladas con la física
// sorteada según los registros del carro real (inercia, giro derecho débil, sensor gradual).
// En 600 pistas de validación: 92 % completadas (antes 78 %) y ~30 % más rápido.
const float U_E = 0.230, KD = 0.310, UMBRAL = 0.458;
const int PASOS_AGUDO = 1;
const int PASOS_TOPE = 5;
const int BUSQUEDA = 5;
const int HUECO_P = 1;
const int SEGUIR_MIN = 6;
const int EXTRA_REVERSA = 1;
const float EXTRA_PROP = 0.0;
const int MARGEN_REVERSA = 0;
int MAX_REVERSA = 38;           // pasos máximos de reversa sin ver la cinta (orden r)
const int SALIR_OTRO = 3;
const int MAX_GIRAR = 36;
int VOLTEAR = 20;               // si al retroceder no reaparece la cinta, cambia de lado (orden w)
const int MIN_REVERSA = 2, MIN_GIRAR = 1;
const float RAZON_CIEGO = 0.38 / 0.22;
const int SALIR_GIRAR = 1;
const int PREP = 1, PREP_MAX = 5;
// MANIOBRA DECIDIDA: si lleva ESCALAR idas y vueltas sin volver a seguir la línea, la siguiente
// reversa dura al menos REV_FUERTE pasos y el avance al tope al menos GIRAR_FUERTE pasos, aunque la
// cinta aparezca o se pierda antes (con ráfagas cortas el motor casi no mueve el carro).
// Se ajustan con las órdenes e, b y a (quedan guardadas). ESCALAR = 0 la desactiva.
int ESCALAR = 3, REV_FUERTE = 6, GIRAR_FUERTE = 4;
// Si el lado salió de un cambio a ciegas (VOLTEAR) y al retroceder reaparece la cinta claramente del
// otro lado, creerle a la cinta (1). Registro real del 29/11/2026: sin esto giraba a la izquierda con la
// cinta a la derecha 6 veces seguidas (~5 s). 0 = nunca, 2 = siempre.
const int LADO_VISTO = 1;

enum Modo { SEGUIR, HUECO, BUSCAR, REVERSA, GIRAR };
const char* NOMBRE_MODO[] = {"seguir", "hueco", "buscar", "reversa", "girar"};

struct Predictivo {
  long t; Modo modo; long n_modo; int lado; long t_centrado; long n_seguir; long n_tope; long n_ciego;
  float e_prev; float e_hist[3]; int n_hist; int i_hist;
  long rev_hasta_ver;            // -1 = todavía no la vio en esta reversa
  long limite_rev; long n_otro; bool volteado; long n_prep; long n_ciego_inicio;
  long n_ciclos; long min_rev_act; long min_gir_act; bool dudoso;

  void reiniciar() {
    t = 0; modo = SEGUIR; n_modo = 0; lado = 1; t_centrado = 0; n_seguir = 0; n_tope = 0; n_ciego = 0;
    e_prev = 0; n_hist = 0; i_hist = 0; rev_hasta_ver = -1; limite_rev = MAX_REVERSA; n_otro = 0;
    volteado = false; n_prep = 0; n_ciego_inicio = 0;
    n_ciclos = 0; min_rev_act = MIN_REVERSA; min_gir_act = MIN_GIRAR; dudoso = false;
  }

  void cambiar(Modo m) {
    modo = m; n_modo = 0; n_seguir = 0;
    bool decidida = ESCALAR && n_ciclos >= ESCALAR;
    if (m == REVERSA) min_rev_act = decidida ? max((long)MIN_REVERSA, (long)REV_FUERTE) : MIN_REVERSA;
    if (m == GIRAR)   min_gir_act = decidida ? max((long)MIN_GIRAR, (long)GIRAR_FUERTE) : MIN_GIRAR;
    if (m == REVERSA) {
      rev_hasta_ver = -1; n_prep = 0; n_ciego_inicio = n_ciego; limite_rev = MAX_REVERSA;
      if (MARGEN_REVERSA) limite_rev = min((long)MAX_REVERSA, redondearPy(n_ciego * RAZON_CIEGO) + MARGEN_REVERSA);
    }
    if (m == GIRAR) n_otro = 0;
  }

  void observar(const Percepcion& p) {
    if (p.l >= UMBRAL && p.r >= UMBRAL) t_centrado = t;
    if (fabs(p.e) > U_E) { lado = p.e > 0 ? 1 : -1; dudoso = false; }
    e_hist[i_hist] = p.e; i_hist = (i_hist + 1) % 3; if (n_hist < 3) n_hist++;
  }

  void decidirPerdida() {
    long desde_centrado = t - t_centrado;
    float maxe = 0; for (int i = 0; i < n_hist; i++) maxe = max(maxe, (float)fabs(e_hist[i]));
    bool simultanea = n_hist > 0 && maxe < 0.3;
    Modo d;
    if (HUECO_P && simultanea && desde_centrado <= 2 && n_seguir >= SEGUIR_MIN) d = HUECO;
    else if ((PASOS_AGUDO && desde_centrado <= PASOS_AGUDO) || (PASOS_TOPE && n_tope >= PASOS_TOPE) || !BUSQUEDA) d = REVERSA;
    else d = BUSCAR;
    cambiar(d);
  }

  int elegir(const Percepcion& p) {
    bool perdida = p.perdida;
    bool ve_l = p.l >= UMBRAL, ve_r = p.r >= UMBRAL;
    bool ve_lado = lado > 0 ? ve_l : ve_r;
    bool ve_otro = lado > 0 ? ve_r : ve_l;

    if (modo == HUECO) {
      if (!perdida) modo = SEGUIR;
      else if (n_modo >= HUECO_P) cambiar(REVERSA);
      else return accionIdx(1, 0);
    }
    if (modo == BUSCAR) {
      if (!perdida) modo = SEGUIR;
      else if (n_modo >= BUSQUEDA) cambiar(REVERSA);
      else return accionIdx(1, lado);
    }
    if (modo == REVERSA) {
      if (!perdida && rev_hasta_ver < 0) {
        rev_hasta_ver = n_modo;
        if ((LADO_VISTO == 2 || (LADO_VISTO == 1 && dudoso)) && fabs(p.e) > U_E) { lado = p.e > 0 ? 1 : -1; dudoso = false; }
      }
      if (rev_hasta_ver >= 0) {
        long extra = EXTRA_REVERSA + redondearPy(EXTRA_PROP * rev_hasta_ver);
        if (n_modo - rev_hasta_ver >= extra && n_modo >= min_rev_act) {
          if (n_prep < PREP && rev_hasta_ver <= PREP_MAX) { n_prep++; return accionIdx(-1, lado); }
          cambiar(GIRAR);
          return accionIdx(1, lado);
        }
      } else if (VOLTEAR && !volteado && n_modo >= redondearPy(n_ciego_inicio * RAZON_CIEGO) + VOLTEAR) {
        lado = -lado; volteado = true; dudoso = true;
      } else if (n_modo >= limite_rev) {
        cambiar(GIRAR);
        return accionIdx(1, lado);
      }
      return accionIdx(-1, -lado);            // la nariz gira hacia `lado`
    }
    if (modo == GIRAR) {
      n_otro = (ve_otro && !ve_lado) ? n_otro + 1 : 0;
      if (perdida) {
        if (n_modo >= MAX_GIRAR) modo = SEGUIR;
        else if (n_modo < min_gir_act) return accionIdx(1, lado);
        else { n_ciclos++; cambiar(REVERSA); return accionIdx(-1, -lado); }
      } else if ((ve_l && ve_r) || (SALIR_OTRO && n_otro >= SALIR_OTRO) || n_modo >= MAX_GIRAR
                 || (SALIR_GIRAR == 1 && ve_lado) || (SALIR_GIRAR == 2 && (ve_l || ve_r))) {
        modo = SEGUIR;
      } else {
        return accionIdx(1, lado);            // sostener el giro
      }
    }
    // ---------- seguir la línea ----------
    if (perdida) { decidirPerdida(); return elegir(p); }
    observar(p);
    n_seguir++;
    if (n_seguir >= 3) n_ciclos = 0;          // ya la sigue: la maniobra funcionó
    float de = p.e - e_prev; e_prev = p.e;
    float ep = p.e + KD * de;
    int giro = fabs(ep) > U_E ? signo(ep) : 0;
    if (giro != 0 && giro == lado && signo(p.e) == lado) n_tope++; else n_tope = 0;
    return accionIdx(1, giro);
  }

  int paso(const Percepcion& p) {
    int a = elegir(p);
    if (p.perdida && accionDir(a) > 0) n_ciego++;
    else if (!p.perdida) { n_ciego = 0; volteado = false; }
    t++; n_modo++;
    return a;
  }
};

// Regla de 3 tiempos (comun.conductor_regla), para comparar
int conductorRegla(const Percepcion& p) {
  if (p.perdida) return accionIdx(-1, -p.lado);
  int giro = p.e > 0.1 ? 1 : (p.e < -0.1 ? -1 : 0);
  return accionIdx(1, giro);
}

