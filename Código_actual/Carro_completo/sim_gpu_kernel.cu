// Kernel CUDA: una vuelta de sim_realista.correr por hilo (conductor predictivo + maniobra de la V).
// Es una traducción LÍNEA POR LÍNEA de sim_realista.correr, simulador.Env._sense, comun.Percepcion,
// conductor_predictivo.ConductorPredictivo y bifurcacion_decidida.ConductorBifurcacionDecidida.
// Los números aleatorios son los MISMOS que en Python (Mersenne Twister de random.Random, con gauss, choice
// y uniform copiados de CPython), así cada vuelta sigue la misma secuencia que en el procesador.
// Si cambias alguno de esos archivos de Python, hay que cambiar esto también (sim_gpu.py --verificar lo detecta).
// Las constantes (#define) las pone sim_gpu.py desde config_carro.py y compañía.

#define MT_N 624
#define MT_M 397

struct MT {
    unsigned int mt[MT_N];
    int mti;
    int has_g;
    double g_next;
};

__device__ unsigned int mt_next(MT* r) {
    unsigned int y;
    if (r->mti >= MT_N) {
        int kk;
        for (kk = 0; kk < MT_N - MT_M; kk++) {
            y = (r->mt[kk] & 0x80000000U) | (r->mt[kk + 1] & 0x7fffffffU);
            r->mt[kk] = r->mt[kk + MT_M] ^ (y >> 1) ^ ((y & 1U) ? 0x9908b0dfU : 0U);
        }
        for (; kk < MT_N - 1; kk++) {
            y = (r->mt[kk] & 0x80000000U) | (r->mt[kk + 1] & 0x7fffffffU);
            r->mt[kk] = r->mt[kk + (MT_M - MT_N)] ^ (y >> 1) ^ ((y & 1U) ? 0x9908b0dfU : 0U);
        }
        y = (r->mt[MT_N - 1] & 0x80000000U) | (r->mt[0] & 0x7fffffffU);
        r->mt[MT_N - 1] = r->mt[MT_M - 1] ^ (y >> 1) ^ ((y & 1U) ? 0x9908b0dfU : 0U);
        r->mti = 0;
    }
    y = r->mt[r->mti++];
    y ^= (y >> 11);
    y ^= (y << 7) & 0x9d2c5680U;
    y ^= (y << 15) & 0xefc60000U;
    y ^= (y >> 18);
    return y;
}

// random.random()
__device__ double rnd(MT* r) {
    unsigned int a = mt_next(r) >> 5, b = mt_next(r) >> 6;
    return ((double)a * 67108864.0 + (double)b) * (1.0 / 9007199254740992.0);
}

// random.gauss(mu, sigma)
__device__ double gauss(MT* r, double mu, double sigma) {
    double z;
    if (r->has_g) {
        z = r->g_next;
        r->has_g = 0;
    } else {
        double x2pi = rnd(r) * (2.0 * 3.141592653589793);
        double g2rad = sqrt(-2.0 * log(1.0 - rnd(r)));
        z = cos(x2pi) * g2rad;
        r->g_next = sin(x2pi) * g2rad;
        r->has_g = 1;
    }
    return mu + z * sigma;
}

// random.choice([-1, 1])
__device__ int choice_pm1(MT* r) {
    unsigned int k;
    do { k = mt_next(r) >> 30; } while (k >= 2);
    return k == 0 ? -1 : 1;
}

__device__ __forceinline__ double dmin2(double a, double b) { return b < a ? b : a; }   // min() de Python
__device__ __forceinline__ double dmax2(double a, double b) { return b > a ? b : a; }   // max() de Python
__device__ __forceinline__ int signo(double x) { return x > 0 ? 1 : (x < 0 ? -1 : 0); }

// acciones: ACTIONS = [(1,-1),(1,0),(1,1),(-1,-1),(-1,0),(-1,1)]
__device__ __forceinline__ int ACC_D(int a) { return a < 3 ? 1 : -1; }
__device__ __forceinline__ int ACC_G(int a) { return (a % 3) - 1; }
__device__ __forceinline__ int ADEL(int g) { return g + 1; }
__device__ __forceinline__ int ATR(int g) { return g + 4; }

// ------------------------------------------------------------------ comun.Percepcion
struct Perc {
    double l, r, e, e_prev;
    int is_lost, n_lost, side, last_a;
};

__device__ void perc_actualizar(Perc* p, double izq, double der, int a) {
    p->e_prev = p->e;
    p->l = izq; p->r = der;
    p->is_lost = (izq < UMBRAL_PERDIDA && der < UMBRAL_PERDIDA);
    p->n_lost = p->is_lost ? p->n_lost + 1 : 0;
    p->e = izq - der;
    if (!p->is_lost && fabs(p->e) > UMBRAL_LADO) p->side = p->e > 0 ? 1 : -1;
    p->last_a = a;
}

// ------------------------------------------------------------------ conductor_predictivo.ConductorPredictivo
enum { SEGUIR = 0, HUECO = 1, BUSCAR = 2, REVERSA = 3, GIRAR = 4 };

// índices de los parámetros (el orden lo fija sim_gpu.PARAMS)
enum {
    P_U_E, P_KD, P_UMBRAL, P_PASOS_AGUDO, P_PASOS_TOPE, P_BUSQUEDA, P_HUECO, P_SEGUIR_MIN, P_EXTRA_REVERSA,
    P_EXTRA_PROP, P_MARGEN_REVERSA, P_MAX_REVERSA, P_SALIR_OTRO, P_MAX_GIRAR, P_VOLTEAR, P_MIN_REVERSA,
    P_MIN_GIRAR, P_RAZON_CIEGO, P_SALIR_GIRAR, P_PREP, P_PREP_MAX, P_ESCALAR, P_REV_FUERTE, P_GIRAR_FUERTE,
    P_LADO_VISTO, P_ATRAS_RECTO, P_OTRO_E, P_LADO_E, P_GIRAR_VISTO, P_LADO_CRUCE, P_PULSO_E, P_PULSO_N,
    P_CONTRA_DE, P_INERCIA, P_INERCIA_AD, P_VER_MIN, P_PICO_MIN, P_ESCALAR_CRECE, P_LADO_ULTIMO,
    P_CICLO_SEGUIR, P_DERIV_RESET, NPAR
};

struct Pred {
    const double* p;
    int t, modo, n_modo, lado, t_centrado, n_seguir, n_tope, n_ciego, n_pulso;
    double e_prev;
    double e_hist[3]; int e_hist_n;           // deque(maxlen=3), del más viejo al más nuevo
    int rev_hasta_ver;                          // -1 = None
    double pico, pico_e, e_ult_visible;
    int t_forzado;
    double limite_rev;
    int n_otro, volteado, dudoso;
    int ultima;                                 // -1 = None
    double e_visto;
    int lado_forzado;                           // 0 = None
    int n_ciclos;
    double min_rev_act, min_gir_act;
    int n_prep, n_recto, n_ciego_inicio;
};

__device__ void pred_reiniciar(Pred* c) {
    c->t = 0; c->modo = SEGUIR; c->n_modo = 0; c->lado = 1; c->t_centrado = 0; c->n_seguir = 0;
    c->n_tope = 0; c->n_ciego = 0; c->e_prev = 0.0; c->n_pulso = 0; c->e_hist_n = 0;
    c->rev_hasta_ver = -1; c->pico = 0.0; c->pico_e = 0.0; c->e_ult_visible = 0.0;
    c->t_forzado = -1000000; c->limite_rev = c->p[P_MAX_REVERSA]; c->n_otro = 0; c->volteado = 0;
    c->dudoso = 0; c->ultima = -1; c->e_visto = 0.0; c->lado_forzado = 0; c->n_ciclos = 0;
    c->min_rev_act = c->p[P_MIN_REVERSA]; c->min_gir_act = c->p[P_MIN_GIRAR];
    c->n_prep = 0; c->n_recto = 0; c->n_ciego_inicio = 0;
}

__device__ void pred_forzar_lado(Pred* c, int lado) {
    c->lado_forzado = lado; c->lado = lado; c->t_forzado = c->t;
}

__device__ void pred_cambiar(Pred* c, int modo) {
    const double* p = c->p;
    c->modo = modo; c->n_modo = 0; c->n_seguir = 0;
    int decidida = (p[P_ESCALAR] != 0) && (c->n_ciclos >= p[P_ESCALAR]);
    double crece = decidida ? p[P_ESCALAR_CRECE] * dmax2(0.0, (double)c->n_ciclos - p[P_ESCALAR]) : 0.0;
    if (modo == REVERSA)
        c->min_rev_act = decidida ? dmax2(p[P_MIN_REVERSA], p[P_REV_FUERTE] + crece) : p[P_MIN_REVERSA];
    if (modo == GIRAR) {
        c->min_gir_act = decidida ? dmax2(p[P_MIN_GIRAR], p[P_GIRAR_FUERTE] + crece) : p[P_MIN_GIRAR];
        if (p[P_GIRAR_VISTO] != 0 && c->rev_hasta_ver >= 0)
            c->min_gir_act = dmax2(c->min_gir_act, p[P_GIRAR_VISTO]);
    }
    if (modo == REVERSA) {
        c->rev_hasta_ver = -1; c->n_prep = 0; c->n_recto = 0; c->pico = 0.0; c->pico_e = 0.0;
        c->n_ciego_inicio = c->n_ciego;
        c->limite_rev = p[P_MAX_REVERSA];
        if (p[P_MARGEN_REVERSA] != 0)
            c->limite_rev = dmin2(p[P_MAX_REVERSA], rint((double)c->n_ciego * p[P_RAZON_CIEGO]) + p[P_MARGEN_REVERSA]);
    }
    if (modo == GIRAR) c->n_otro = 0;
}

__device__ __forceinline__ int pred_atras(Pred* c) {
    return ATR(c->n_modo < c->p[P_INERCIA] ? c->lado : -c->lado);
}
__device__ __forceinline__ int pred_girar(Pred* c) {
    return ADEL(c->n_modo < c->p[P_INERCIA_AD] ? -c->lado : c->lado);
}

__device__ void pred_observar(Pred* c, const Perc* pc, double e) {
    const double* p = c->p;
    if (pc->l >= p[P_UMBRAL] && pc->r >= p[P_UMBRAL]) c->t_centrado = c->t;
    if (fabs(e) > p[P_LADO_E]) {
        c->lado = e > 0 ? 1 : -1; c->dudoso = 0;
    } else if (p[P_LADO_CRUCE] != 0 && fabs(e) > p[P_LADO_CRUCE] && c->e_hist_n > 0
               && fabs(c->e_hist[c->e_hist_n - 1]) > p[P_U_E]
               && signo(c->e_hist[c->e_hist_n - 1]) == -signo(e)) {
        c->lado = signo(e); c->dudoso = 0;
    }
    if (c->e_hist_n < 3) {
        c->e_hist[c->e_hist_n++] = e;
    } else {
        c->e_hist[0] = c->e_hist[1]; c->e_hist[1] = c->e_hist[2]; c->e_hist[2] = e;
    }
}

__device__ void pred_usar_lado_ultimo(Pred* c) {
    const double* p = c->p;
    if (p[P_LADO_ULTIMO] != 0 && fabs(c->e_ult_visible) > p[P_LADO_ULTIMO] && c->t - c->t_forzado > 20)
        c->lado = c->e_ult_visible > 0 ? 1 : -1;
}

__device__ void pred_decidir_perdida(Pred* c) {
    const double* p = c->p;
    pred_usar_lado_ultimo(c);
    if (p[P_CICLO_SEGUIR] > 3 && c->n_seguir < p[P_CICLO_SEGUIR]) c->n_ciclos += 1;
    int desde_centrado = c->t - c->t_centrado;
    int simultanea = 0;
    if (c->e_hist_n > 0) {
        double m = fabs(c->e_hist[0]);
        for (int i = 1; i < c->e_hist_n; i++) m = dmax2(m, fabs(c->e_hist[i]));
        simultanea = m < 0.3;
    }
    int decision;
    if (p[P_HUECO] != 0 && simultanea && desde_centrado <= 2 && c->n_seguir >= p[P_SEGUIR_MIN])
        decision = HUECO;
    else if ((p[P_PASOS_AGUDO] != 0 && desde_centrado <= p[P_PASOS_AGUDO])
             || (p[P_PASOS_TOPE] != 0 && c->n_tope >= p[P_PASOS_TOPE])
             || p[P_BUSQUEDA] == 0)
        decision = REVERSA;
    else
        decision = BUSCAR;
    pred_cambiar(c, decision);
}

__device__ int pred_elegir(Pred* c, const Perc* pc) {
    const double* p = c->p;
    for (;;) {                                   // la llamada recursiva de Python es un `continue`
        int perdida = pc->is_lost;
        int ve_l = pc->l >= p[P_UMBRAL], ve_r = pc->r >= p[P_UMBRAL];
        int ve_lado = c->lado > 0 ? ve_l : ve_r;
        int ve_otro = c->lado > 0 ? ve_r : ve_l;

        if (c->modo == HUECO) {
            if (!perdida) c->modo = SEGUIR;
            else if (c->n_modo >= p[P_HUECO]) pred_cambiar(c, REVERSA);
            else return ADEL(0);
        }
        if (c->modo == BUSCAR) {
            if (!perdida) c->modo = SEGUIR;
            else if (c->n_modo >= p[P_BUSQUEDA]) pred_cambiar(c, REVERSA);
            else return ADEL(c->lado);
        }
        if (c->modo == REVERSA) {
            double m = dmax2(pc->l, pc->r);
            int paso_pico = (p[P_PICO_MIN] != 0) && c->pico >= p[P_PICO_MIN] && m < 0.7 * c->pico;
            if (m > c->pico) { c->pico = m; c->pico_e = pc->e; }
            if (c->rev_hasta_ver < 0 && ((!perdida && m >= p[P_VER_MIN]) || paso_pico)) {
                c->rev_hasta_ver = c->n_modo;
                double e = paso_pico ? c->pico_e : pc->e;
                if ((p[P_LADO_VISTO] == 2 || (p[P_LADO_VISTO] == 1 && c->dudoso)) && fabs(e) > p[P_U_E]) {
                    c->lado = e > 0 ? 1 : -1; c->dudoso = 0;
                }
            }
            if (c->rev_hasta_ver >= 0) {
                double extra = p[P_EXTRA_REVERSA] + rint(p[P_EXTRA_PROP] * (double)c->rev_hasta_ver);
                if (c->n_modo - c->rev_hasta_ver >= extra && c->n_modo >= c->min_rev_act) {
                    if (c->n_recto < p[P_ATRAS_RECTO]) { c->n_recto += 1; return ATR(0); }
                    if (c->n_prep < p[P_PREP] && c->rev_hasta_ver <= p[P_PREP_MAX]) { c->n_prep += 1; return ATR(c->lado); }
                    pred_cambiar(c, GIRAR);
                    return pred_girar(c);
                }
            } else if (perdida && p[P_VOLTEAR] != 0 && !c->volteado
                       && c->n_modo >= rint((double)c->n_ciego_inicio * p[P_RAZON_CIEGO]) + p[P_VOLTEAR]) {
                c->lado = -c->lado; c->volteado = 1; c->dudoso = 1;
            } else if (c->n_modo >= c->limite_rev) {
                pred_cambiar(c, GIRAR);
                return pred_girar(c);
            }
            return pred_atras(c);
        }
        if (c->modo == GIRAR) {
            int otro = (ve_otro && !ve_lado) || (p[P_OTRO_E] != 0 && !perdida && signo(pc->e) == -c->lado
                                                && fabs(pc->e) > p[P_OTRO_E]);
            c->n_otro = otro ? c->n_otro + 1 : 0;
            if (perdida) {
                if (c->n_modo >= p[P_MAX_GIRAR]) {
                    c->modo = SEGUIR;
                } else if (c->n_modo < c->min_gir_act) {
                    return pred_girar(c);
                } else {
                    c->n_ciclos += 1;
                    pred_usar_lado_ultimo(c);
                    pred_cambiar(c, REVERSA);
                    return pred_atras(c);
                }
            } else if ((ve_l && ve_r) || (p[P_SALIR_OTRO] != 0 && c->n_otro >= p[P_SALIR_OTRO])
                       || c->n_modo >= p[P_MAX_GIRAR]
                       || (p[P_SALIR_GIRAR] == 1 && ve_lado) || (p[P_SALIR_GIRAR] == 2 && (ve_l || ve_r))) {
                c->modo = SEGUIR;
            } else {
                return pred_girar(c);
            }
        }
        // ---------- seguir la línea ----------
        if (perdida) {
            pred_decidir_perdida(c);
            continue;
        }
        double e = pc->e;
        pred_observar(c, pc, e);
        c->n_seguir += 1;
        if (c->n_seguir >= dmax2(3.0, p[P_CICLO_SEGUIR])) c->n_ciclos = 0;
        double de = e - c->e_prev;
        c->e_prev = e;
        double ep = e + p[P_KD] * de;
        int giro = fabs(ep) > p[P_U_E] ? signo(ep) : 0;
        if (giro != 0 && p[P_PULSO_E] != 0 && fabs(ep) < p[P_PULSO_E]) {
            if (c->n_pulso % (int)p[P_PULSO_N]) giro = 0;
            c->n_pulso += 1;
        } else {
            c->n_pulso = 0;
        }
        if (giro == 0 && p[P_CONTRA_DE] != 0 && fabs(de) > p[P_CONTRA_DE] && signo(de) == -signo(e)
            && fabs(e) < p[P_U_E])
            giro = signo(de);
        if (giro != 0 && giro == c->lado && signo(e) == c->lado) c->n_tope += 1;
        else c->n_tope = 0;
        return ADEL(giro);
    }
}

__device__ int pred_call(Pred* c, const Perc* pc) {
    if (c->ultima >= 0 && (pc->last_a != c->ultima || pc->e_prev != c->e_visto)) {
        pred_cambiar(c, SEGUIR); c->n_tope = 0; c->n_ciego = 0;
        c->lado = c->lado_forzado == 0 ? pc->side : c->lado_forzado;
        c->t_centrado = c->t; c->e_hist_n = 0; c->dudoso = 0;
        if (c->p[P_DERIV_RESET] != 0) c->e_prev = pc->e;   // deriv_reset: no comparar contra el error de antes
    }
    if (!pc->is_lost) c->e_ult_visible = pc->e;
    c->lado_forzado = 0;
    c->e_visto = pc->e;
    int a = pred_elegir(c, pc);
    if (pc->is_lost && ACC_D(a) > 0) c->n_ciego += 1;
    else if (!pc->is_lost) { c->n_ciego = 0; c->volteado = 0; }
    c->ultima = a;
    c->t += 1; c->n_modo += 1;
    return a;
}

// ------------------------------------------------------------------ bifurcacion_decidida.ConductorBifurcacionDecidida
enum { F_NADA = 0, F_BUSCAR_ATRAS, F_REVERSA, F_ATRAS_RECTO, F_AVANCE, F_BORDE, F_ACERCAR, F_ENTRAR, F_VOLVER, F_ATRAS_TRONCO };

// parámetros de la maniobra (bifurcacion_decidida.PARAMETROS), uno por candidato; orden = sim_gpu.BIF_PARAMS
enum { B_BUSCAR_ATRAS, B_REVERSA, B_GIRO_REVERSA, B_AVANCE_MIN, B_AVANCE, B_CORTAR, B_VENTANA, B_BUSCA, B_BUSCA_ATRAS,
       B_MEMORIA, B_UMBRAL, B_COMPROMETIDO, B_ATRAS_RECTO, B_ACERCAR_CM, B_VOLVER, B_VOLVER_EXTRA, B_ENTRAR,
       B_ENTRAR_DER, B_ATRAS_EXTRA, B_ATRAS_EXTRA_DER, B_ACERCAR_DER, B_BUSCAR_ATRAS_DER, B_REVERSA_DER,
       B_AVANCE_DER, B_ATRAS_TRONCO, B_ATRAS_TRONCO_DER, B_ATRAS_TRONCO_DOS,
       B_REVERSA_MAX_CM, B_VENTANA_AD, B_BUSCA_FIN, B_BORDE_MIN, B_POST_BLOQUEO,
       B_REV_PRESUPUESTO, B_POST_AVANCE, B_POST_FORZAR, NBP };

#define CAMINO_MAX 384
#define PLAN_MAX 768

struct Bif {
    const double* p;
    int lado, fase, n, n_fase, ultimo, perdido;
    double recorrido;                 // odometría desde el aviso (m)
    int n_camino;                     // acciones desde la última lectura con cinta (solo si volver)
    int n_plan, i_plan;               // regreso al último negro
    int desborde;                     // 1 si camino/plan no cupieron (la vuelta no sería igual a Python)
    int n_extra;                      // atras_extra: pasos atrás que faltan para ganar ángulo
    int n_tronco;                     // atras_tronco: pasos atrás rectos para volver a la división
    int n_ad;                         // pasos ADELANTE desde el aviso (ventana_ad)
    int n_borde, n_post;              // pasos siguiendo el borde con la cinta vista; pasos de post_bloqueo que quedan
    int n_rev_v, n_post_av;           // rev_presupuesto: pasos atrás desde el aviso; pasos de post_avance que quedan
    signed char camino[CAMINO_MAX];
    signed char plan[PLAN_MAX];
};

__device__ __forceinline__ void bif_cambiar(Bif* b, int fase) { b->fase = fase; b->n_fase = 1; }

// _lado(k): k_der si la rama pedida es la derecha y k_der >= 0
__device__ __forceinline__ double bif_lado(const Bif* b, int k, int k_der) {
    return (b->lado < 0 && b->p[k_der] >= 0) ? b->p[k_der] : b->p[k];
}

__device__ void bif_terminar(Bif* b, Pred* c) {
    b->fase = F_NADA;
    b->n_post = (int)b->p[B_POST_BLOQUEO];
    b->n_post_av = (int)b->p[B_POST_AVANCE];
    pred_forzar_lado(c, b->p[B_COMPROMETIDO] != 0 ? b->lado : b->ultimo);
}

// _armar_regreso: deshacer el camino (mismo giro, sentido contrario) + volver_extra pasos hacia la rama
__device__ void bif_armar_regreso(Bif* b) {
    double acum = 0.0;
    b->n_plan = 0; b->i_plan = 0;
    for (int i = b->n_camino - 1; i >= 0; i--) {
        int a = b->camino[i], d = ACC_D(a), g = ACC_G(a);
        acum += d < 0 ? RAZON_V3 : INV_RAZON_V3;
        while (acum >= 1.0) {
            if (b->n_plan < PLAN_MAX) b->plan[b->n_plan++] = (signed char)(d < 0 ? ADEL(g) : ATR(g));
            else b->desborde = 1;
            acum -= 1.0;
        }
    }
    for (int i = 0; i < (int)b->p[B_VOLVER_EXTRA]; i++) {
        if (b->n_plan < PLAN_MAX) b->plan[b->n_plan++] = (signed char)ADEL(b->lado);
        else b->desborde = 1;
    }
    b->n_camino = 0;
}

__device__ int bif_decidir(Bif* b, Pred* c, const Perc* pc) {
    int lado = b->lado;
    b->n += 1; b->n_fase += 1;
    int ve_l = pc->l >= b->p[B_UMBRAL], ve_r = pc->r >= b->p[B_UMBRAL];
    if (ve_l != ve_r) b->ultimo = ve_l ? 1 : -1;
    double afuera = lado > 0 ? pc->l : pc->r;
    double adentro = lado > 0 ? pc->r : pc->l;

    if (b->fase == F_ACERCAR) {                 // v3) el conductor normal hasta llegar a la V
        double meta = (lado < 0 && b->p[B_ACERCAR_DER] != 0) ? b->p[B_ACERCAR_DER] : b->p[B_ACERCAR_CM];
        if (b->recorrido >= meta / 100) { bif_cambiar(b, F_ENTRAR); b->n = 0; b->n_ad = 0; }
        else return pred_call(c, pc);
    }
    if (b->fase == F_ENTRAR) {                  // v3) girar al tope hacia la rama pedida
        if (b->n_fase > b->p[B_ENTRAR] + (lado < 0 ? b->p[B_ENTRAR_DER] : 0.0)) bif_cambiar(b, F_BORDE);
        else return ADEL(lado);
    }
    if (b->fase == F_VOLVER) {                  // v3) deshaciendo el camino hasta el último negro
        if (!pc->is_lost) { bif_cambiar(b, F_BORDE); b->n_plan = 0; b->i_plan = 0; }
        else if (b->i_plan < b->n_plan) return b->plan[b->i_plan++];
        else { bif_terminar(b, c); return pred_call(c, pc); }
    }
    int tope = b->p[B_REVERSA_MAX_CM] != 0 && b->recorrido <= -b->p[B_REVERSA_MAX_CM] / 100;
    if (tope && (b->fase == F_BUSCAR_ATRAS || b->fase == F_ATRAS_TRONCO || b->fase == F_REVERSA || b->fase == F_ATRAS_RECTO))
        bif_cambiar(b, F_AVANCE);                    // ya retrocedió lo permitido: forzar el giro hacia la rama
    if (b->fase == F_BUSCAR_ATRAS && b->n_fase == 1 && !pc->is_lost) {   // al empezar ve la cinta: volver recto
        b->n_tronco = (int)(bif_lado(b, B_ATRAS_TRONCO, B_ATRAS_TRONCO_DER) + ((ve_l && ve_r) ? b->p[B_ATRAS_TRONCO_DOS] : 0.0));
        if (b->n_tronco > 0) bif_cambiar(b, F_ATRAS_TRONCO);
    }
    if (b->fase == F_ATRAS_TRONCO) {
        if (b->n_fase > b->n_tronco) bif_cambiar(b, F_REVERSA);
        else return ATR(0);
    }
    if (b->fase == F_BUSCAR_ATRAS) {
        if (!pc->is_lost || b->n_fase > bif_lado(b, B_BUSCAR_ATRAS, B_BUSCAR_ATRAS_DER)) bif_cambiar(b, F_REVERSA);
        else return ATR(0);
    }
    if (b->fase == F_REVERSA) {
        if (b->n_fase > bif_lado(b, B_REVERSA, B_REVERSA_DER)) bif_cambiar(b, F_ATRAS_RECTO);
        else return ATR(b->p[B_GIRO_REVERSA] != 0 ? -lado : 0);
    }
    if (b->fase == F_ATRAS_RECTO) {
        if (b->n_fase > b->p[B_ATRAS_RECTO]) bif_cambiar(b, F_AVANCE);
        else return ATR(0);
    }
    if (b->fase == F_AVANCE) {
        int en_borde = afuera < b->p[B_UMBRAL] && b->p[B_UMBRAL] <= adentro;
        if (b->n_fase > bif_lado(b, B_AVANCE, B_AVANCE_DER) || (b->p[B_CORTAR] != 0 && b->n_fase > b->p[B_AVANCE_MIN] && en_borde))
            bif_cambiar(b, F_BORDE);
        else return ADEL(lado);
    }
    if (b->fase == F_BORDE) {
        if ((b->p[B_VENTANA_AD] != 0 ? b->n_ad : b->n) >= b->p[B_VENTANA] && !pc->is_lost
            && b->n_borde >= b->p[B_BORDE_MIN]) {
            bif_terminar(b, c);
            return pred_call(c, pc);
        }
        if (b->n_extra > 0) {                       // atras_extra: terminar de ganar ángulo aunque no la vea
            b->n_extra -= 1;
            return ATR(-lado);
        }
        if (pc->is_lost && b->p[B_VOLVER] != 0 && b->n_camino > 0 && !b->perdido) {
            bif_armar_regreso(b); bif_cambiar(b, F_VOLVER);   // v3: volver al último negro
            if (b->i_plan < b->n_plan) return b->plan[b->i_plan++];
            b->desborde = 1;                                   // en Python: pop de una lista vacía (error)
            return ADEL(0);
        }
        if (pc->is_lost) {
            b->perdido += 1;
            int hacia = b->p[B_COMPROMETIDO] != 0 ? lado : (b->p[B_MEMORIA] != 0 ? b->ultimo : lado);
            if (b->perdido <= b->p[B_BUSCA]) return ADEL(hacia);
            if (b->perdido <= b->p[B_BUSCA] + b->p[B_BUSCA_ATRAS]) return tope ? ADEL(hacia) : ATR(-hacia);
            if (b->perdido <= b->p[B_BUSCA] + b->p[B_BUSCA_ATRAS] + b->p[B_BUSCA_FIN]) return ADEL(hacia);
            bif_terminar(b, c);
            return pred_call(c, pc);
        }
        if (b->perdido > b->p[B_BUSCA])            // la reencontró retrocediendo: ganar ángulo antes de avanzar
            b->n_extra = (int)(b->p[B_ATRAS_EXTRA] + (lado < 0 ? b->p[B_ATRAS_EXTRA_DER] : 0.0));
        b->perdido = 0;
        b->n_borde += 1;                              // un paso más siguiendo el borde con la cinta vista
        int giro;
        if (afuera >= b->p[B_UMBRAL]) giro = lado;
        else if (adentro < b->p[B_UMBRAL]) giro = b->p[B_COMPROMETIDO] != 0 ? 0 : -lado;
        else giro = 0;
        return ADEL(giro);
    }
    return pred_call(c, pc);
}

// ConductorBifurcacionDecidida.__call__
__device__ int bif_bloquear(Bif* b, int a) {           // post_bloqueo
    if (b->n_post > 0) {
        b->n_post -= 1;
        if (ACC_D(a) > 0 && (ACC_G(a) == -b->lado || (b->p[B_POST_FORZAR] != 0 && ACC_G(a) == 0)))
            return ADEL(b->p[B_POST_FORZAR] != 0 ? b->lado : 0);
    }
    return a;
}

__device__ int bif_presupuesto(Bif* b, int a) {        // rev_presupuesto
    if (b->p[B_REV_PRESUPUESTO] != 0 && (b->fase != F_NADA || b->n_post_av > 0) && ACC_D(a) < 0) {
        if (b->n_rev_v >= b->p[B_REV_PRESUPUESTO]) return ADEL(b->lado);
        b->n_rev_v += 1;
    }
    return a;
}

__device__ int bif_call(Bif* b, Pred* c, const Perc* pc) {
    if (b->fase == F_NADA) {
        int a0 = bif_bloquear(b, pred_call(c, pc));
        if (b->n_post_av > 0) { a0 = bif_presupuesto(b, a0); b->n_post_av -= 1; }
        return a0;
    }
    int a = bif_decidir(b, c, pc);
    if (b->fase == F_NADA) a = bif_bloquear(b, a);
    a = bif_presupuesto(b, a);
    int d = ACC_D(a);
    b->recorrido += d > 0 ? M_ADELANTE : (d < 0 ? -M_ATRAS : 0.0);
    b->n_ad += d > 0;
    if (b->p[B_VOLVER] != 0) {                  // el camino solo se usa para volver
        if (!pc->is_lost) b->n_camino = 0;      // el último negro es aquí
        if (b->n_camino < CAMINO_MAX) b->camino[b->n_camino++] = (signed char)a;
        else b->desborde = 1;
    }
    return a;
}

__device__ void bif_avisar(Bif* b, int lado) {
    b->lado = lado; b->fase = b->p[B_ACERCAR_CM] != 0 ? F_ACERCAR : F_BUSCAR_ATRAS; b->n = 0; b->n_fase = 0;
    b->ultimo = lado; b->perdido = 0; b->n_camino = 0; b->n_plan = 0; b->i_plan = 0; b->recorrido = 0.0; b->n_extra = 0; b->n_ad = 0;
    b->n_borde = 0; b->n_post = 0; b->n_rev_v = 0; b->n_post_av = 0;
}

// ------------------------------------------------------------------ verde: pi_conducir.RetrocesoVerde
// (01/12/2026, desktop) la acción "retroceder" del verde, como pi_conducir.RetrocesoVerde + accion_reversa_siguiendo.
#define RV_MAX 128

struct RV {
    int visto, volviendo, n_perdida, intentos, extra;
    int n_cam; signed char cam[RV_MAX];
    int n_plan, i_plan; signed char plan[RV_MAX];
    int desborde;
};

__device__ void rv_init(RV* r) {
    r->visto = 0; r->volviendo = 0; r->n_perdida = 0; r->intentos = 0; r->extra = 0;
    r->n_cam = 0; r->n_plan = 0; r->i_plan = 0; r->desborde = 0;
}

// pi_conducir.accion_reversa_siguiendo
__device__ __forceinline__ int rev_sig(const Perc* pc, int paso) {
    int g;
    if (pc->is_lost) g = -pc->side;
    else if (fabs(pc->e) > 0.3) g = (paso % 2 == 0) ? (pc->e > 0 ? -1 : 1) : 0;
    else g = 0;
    return ATR(g);
}

__device__ __forceinline__ void rv_push_cam(RV* r, int a) {
    if (r->n_cam < RV_MAX) r->cam[r->n_cam++] = (signed char)a; else r->desborde = 1;
}

__device__ __forceinline__ void rv_push_plan(RV* r, int a) {
    if (r->n_plan < RV_MAX) r->plan[r->n_plan++] = (signed char)a; else r->desborde = 1;
}

// RetrocesoVerde._armar_regreso
__device__ void rv_armar(RV* r, int lado) {
    int atras = 0, hay_adelante = 0, primero_g = 0, primero = 1;
    double acum = 0.0;
    r->n_plan = 0; r->i_plan = 0;
    for (int i = r->n_cam - 1; i >= 0; i--) {
        int a0 = r->cam[i], d = -ACC_D(a0), g = ACC_G(a0);   // (-d, g) de reversed(camino)
        if (primero) { primero_g = g; primero = 0; }
        if (d > 0) {
            atras += 1;
            acum += RAZON_VERDE;
            while (acum >= 1.0) { rv_push_plan(r, ADEL(g)); hay_adelante = 1; acum -= 1.0; }
        } else {
            rv_push_plan(r, ATR(g));
        }
    }
    if (atras && !hay_adelante) rv_push_plan(r, ADEL(primero_g));
    for (int i = 0; i < VOLVER_EXTRA; i++) rv_push_plan(r, ADEL(lado));
    r->volviendo = 1; r->intentos += 1; r->n_cam = 0;
}

// RetrocesoVerde.paso: devuelve la acción o -1 (None); *lenta y *extra como en Python
__device__ int rv_paso(RV* r, const Perc* pc, int n, int acabado, int* lenta, int* extra) {
    for (;;) {
        if (!pc->is_lost) {
            r->visto = 1; r->n_cam = 0; r->n_plan = 0; r->i_plan = 0; r->volviendo = 0; r->n_perdida = 0;
            if (acabado) return -1;
            int a = rev_sig(pc, n); rv_push_cam(r, a); *lenta = 1; *extra = 0; return a;
        }
        if (r->volviendo) {
            if (r->i_plan >= r->n_plan) return -1;
            int a = r->plan[r->i_plan++];
            r->extra += 1;
            if (r->extra > RETRO_EXTRA_MAX) return -1;
            *lenta = 0; *extra = 1; return a;
        }
        r->n_perdida += 1;
        if (r->visto && r->intentos < VOLVER_INTENTOS && r->n_cam > 0 && (r->n_perdida >= 2 || acabado)) {
            rv_armar(r, pc->side);
            continue;                                // return self.paso(perc, n, tiempo_acabado)
        }
        if (acabado) return -1;
        if (r->n_perdida > RETRO_PERDIDA) return -1;
        int a = rev_sig(pc, n); rv_push_cam(r, a); *lenta = 1; *extra = 0; return a;
    }
}

// ------------------------------------------------------------------ datos de cada semilla
// enteros por semilla
enum { SI_OFF, SI_N, SI_RETARDO, SI_IDX, SI_NBIF, SI_PSIDE, SI_PLAST, SI_PNLOST, SI_PLOST,
       SI_BIF_IM, SI_BIF_LADO = SI_BIF_IM + MAXB, SI_BIF_AVISO = SI_BIF_LADO + MAXB, SI_BIF_I0 = SI_BIF_AVISO + MAXB,
       NSI = SI_BIF_I0 + MAXB };
// reales por semilla
enum { SF_V_AD, SF_V_AT, SF_DMAX, SF_DMAX_DER, SF_T_TOPE, SF_T_CENTRO, SF_TAU, SF_PATINA, SF_GOLPE,
       SF_GOLPE_GRANDE, SF_PEGA, SF_FRICCION, SF_VIBRA, SF_CORRE, SF_CALIB, SF_BRILLO_MIN, SF_SIG, SF_RUIDO,
       SF_FASE0, SF_FASE1, SF_LARGO0, SF_LARGO1, SF_X, SF_Y, SF_TH, SF_OFF, SF_PL, SF_PR, SF_PE, SF_PEPREV,
       SF_GIRO, SF_CORRIDO, SF_TORCER, SF_THT, NSF = SF_THT + MAXB };
// resultados por vuelta
enum { O_OK, O_IDX, O_T, O_REV, O_LARGAS, O_ATASCOS, O_PERDIDAS, O_SEGUIR, O_CRUCES, O_RAMA, O_NREV,
       O_PASOS_REV, O_REV16, O_DESBORDE, O_TOMADA, O_LLEGADA = O_TOMADA + MAXB, O_MAN = O_LLEGADA + 4 * MAXB,
       O_VERDE = O_MAN + 6, NOUT = O_VERDE + 12 };

struct Env {
    double x, y, th, off;
    int idx, rama, lost;
    const double* pts; const double* alt; const unsigned char* en_bif; int N;
    double sig, ruido;
    MT* rng;
};

// simulador.Env._sense
__device__ void sense(Env* env, double* l_out, double* r_out) {
    double c = cos(env->th), s = sin(env->th);
    int lo = env->idx - 40; if (lo < 0) lo = 0;
    int hi = env->idx + 60; if (hi > env->N) hi = env->N;
    int con_bif = 0;
    for (int i = lo; i < hi; i++) if (env->en_bif[i]) { con_bif = 1; break; }
    double px0 = env->x + SX * c - SY * s, py0 = env->y + SX * s + SY * c;
    double nsy = -SY;
    double px1 = env->x + SX * c - nsy * s, py1 = env->y + SX * s + nsy * c;
    double mejor_tot = 0.0; int mejor_k = 0, mejor_j = -1;
    double dmin0 = __longlong_as_double(0x7ff0000000000000LL), dmin1 = dmin0;   // np.inf
    for (int j = 0; j < (con_bif ? 2 : 1); j++) {
        const double* w = j == 0 ? env->pts : env->alt;
        double best = 0.0; int bk = -1; double m0 = 0.0, m1 = 0.0;
        for (int i = lo; i < hi; i++) {
            double wx = w[2 * i], wy = w[2 * i + 1];
            double ax = wx - px0, ay = wy - py0, bx = wx - px1, by = wy - py1;
            double d0 = ax * ax + ay * ay;
            double d1 = bx * bx + by * by;
            double tot = d0 + d1;
            if (bk < 0) { best = tot; bk = i - lo; m0 = d0; m1 = d1; }
            else {
                if (tot < best) { best = tot; bk = i - lo; }
                if (d0 < m0) m0 = d0;
                if (d1 < m1) m1 = d1;
            }
        }
        if (mejor_j < 0 || best < mejor_tot) { mejor_tot = best; mejor_k = bk; mejor_j = j; }
        dmin0 = dmin2(dmin0, m0); dmin1 = dmin2(dmin1, m1);
    }
    env->idx = lo + mejor_k;
    env->rama = mejor_j == 0 ? 1 : -1;
    env->off = sqrt(dmax2(0.0, mejor_tot / 2 - SY2));
    double lect[2]; double dd[2] = {dmin0, dmin1};
    double sig2 = env->sig * env->sig;
    for (int q = 0; q < 2; q++) {
        double dist = dmax2(0.0, sqrt(dd[q]) - MEDIO_ANCHO);
        double v = exp(-(dist * dist) / sig2) + gauss(env->rng, 0.0, env->ruido);
        lect[q] = dmin2(1.0, dmax2(0.0, v));
    }
    *l_out = lect[0]; *r_out = lect[1];
}

extern "C" __global__ void correr_vueltas(
    int n_vueltas, int n_semillas, int base,
    const double* __restrict__ params, const int* __restrict__ espera, const double* __restrict__ bparams,
    const int* __restrict__ verde_t,
    const int* __restrict__ si, const double* __restrict__ sf,
    const unsigned int* __restrict__ mt0, const double* __restrict__ gn0, const int* __restrict__ hg0,
    const double* __restrict__ pts, const double* __restrict__ alt, const unsigned char* __restrict__ en_bif,
    int* __restrict__ out)
{
    int tid = blockIdx.x * blockDim.x + threadIdx.x;
    if (tid >= n_vueltas) return;
    int gid = base + tid;
    int cand = gid / n_semillas, sem = gid % n_semillas;
    const int* I = si + sem * NSI;
    const double* F = sf + sem * NSF;

    MT rng, erng;
    for (int i = 0; i < MT_N; i++) { rng.mt[i] = mt0[sem * 2 * (MT_N + 1) + i]; erng.mt[i] = mt0[(sem * 2 + 1) * (MT_N + 1) + i]; }
    rng.mti = mt0[sem * 2 * (MT_N + 1) + MT_N]; erng.mti = mt0[(sem * 2 + 1) * (MT_N + 1) + MT_N];
    rng.has_g = hg0[sem * 2]; rng.g_next = gn0[sem * 2];
    erng.has_g = hg0[sem * 2 + 1]; erng.g_next = gn0[sem * 2 + 1];

    Env env;
    env.N = I[SI_N]; env.pts = pts + 2 * I[SI_OFF]; env.alt = alt + 2 * I[SI_OFF]; env.en_bif = en_bif + I[SI_OFF];
    env.x = F[SF_X]; env.y = F[SF_Y]; env.th = F[SF_TH]; env.off = F[SF_OFF]; env.idx = I[SI_IDX];
    env.rama = 1; env.lost = 0; env.sig = F[SF_SIG]; env.ruido = F[SF_RUIDO]; env.rng = &erng;

    const double v_ad = F[SF_V_AD], v_at = F[SF_V_AT], dmax = F[SF_DMAX], dmax_der = F[SF_DMAX_DER];
    const double t_tope = F[SF_T_TOPE], t_centro = F[SF_T_CENTRO], tau = F[SF_TAU], patina = F[SF_PATINA];
    const double f_golpe = F[SF_GOLPE], f_golpe_grande = F[SF_GOLPE_GRANDE], f_pega = F[SF_PEGA];
    const double f_friccion = F[SF_FRICCION], f_vibra = F[SF_VIBRA], f_corre = F[SF_CORRE];
    const double calib = F[SF_CALIB], brillo_min = F[SF_BRILLO_MIN];
    const double fase0 = F[SF_FASE0], fase1 = F[SF_FASE1], largo0 = F[SF_LARGO0], largo1 = F[SF_LARGO1];
    const int retardo = I[SI_RETARDO], nbif = I[SI_NBIF];
    const int espera_giro = espera[cand];

    Perc perc;
    perc.l = F[SF_PL]; perc.r = F[SF_PR]; perc.e = F[SF_PE]; perc.e_prev = F[SF_PEPREV];
    perc.side = I[SI_PSIDE]; perc.last_a = I[SI_PLAST]; perc.n_lost = I[SI_PNLOST]; perc.is_lost = I[SI_PLOST];

    Pred pol; pol.p = params + cand * NPAR; pred_reiniciar(&pol);
    Bif bif; bif.p = bparams + cand * NBP; bif.lado = 0; bif.fase = F_NADA; bif.n = 0; bif.n_fase = 0; bif.ultimo = 0;
    bif.perdido = 0; bif.recorrido = 0.0; bif.n_camino = 0; bif.n_plan = 0; bif.i_plan = 0; bif.desborde = 0;
    bif.n_extra = 0; bif.n_tronco = 0; bif.n_ad = 0; bif.n_borde = 0; bif.n_post = 0; bif.n_rev_v = 0; bif.n_post_av = 0;

    int bif_avisada[MAXB], bif_tomada[MAXB], lleg_e[MAXB], lleg_r[MAXB], lleg_p[MAXB], lleg_a[MAXB], k_av = 0;
    for (int k = 0; k < MAXB; k++) {
        bif_avisada[k] = 0; bif_tomada[k] = 0; lleg_e[k] = -1; lleg_r[k] = 0; lleg_p[k] = 0; lleg_a[k] = 0;
    }

    int q_d = 1, q_g = 0;                       // cola = [(1, 0)] * retardo  (retardo 0 o 1)
    int pre = 0, pendiente = 0, d_ant = 0, g_ant = 0, a = 1;
    double v_real = 0.0, delta = 0.0; int pegado = 0, n_pegado = 0, d_cmd_ant = 0;
    int done = 0, ok = 0, t = 0, rev = 0, seguidas = 0, largas = 0, atascos = 0;
    int n_rev = 0, pasos_rev = 0, rev16 = 0;
    int ref_idx = env.idx, ref_t = 0;
    int perdidas = 0, seguir = 0, cruces = 0, e_prev_ok = 0, vis_prev = 1;
    double e_prev = 0.0;
    (void)g_ant;

    int pasos_man = 0, rev_man = 0, n_rev_man = 0, rev16_man = 0, atascos_man = 0, ini_man = 0, pasos_pausa = 0;
    // verde (sim_realista: verde=(paso, fábrica)); verde_t[sem] < 0 = sin verde
    const int vt = VERDE_MODO ? verde_t[sem] : -1;
    RV rv; int retro = 0, verde_hecho = 0, lenta = 0, t_fin = 0;
    int v_activa = 0, v_t0 = -1, v_pasos = 0, v_smax = 0, v_adel = 0, v_tramos = 0, v_seg = 0, v_atras = 0, v_salio = 0;
    int v_fin_perdida = -1; double v_offmax = 0.0, v_finoff = 0.0;
    while (!done) {
        int man = bif.fase != F_NADA;               // este paso lo decide la maniobra de la V
        if (vt >= 0 && !verde_hecho && t == vt) {
            verde_hecho = 1; retro = 1; rv_init(&rv); t_fin = t + T_VERDE; v_activa = 1; v_t0 = t;
        }
        if (!pre && !pendiente) {
            if (retro) {
                int ln = 0, ex = 0;
                int ar = rv_paso(&rv, &perc, t, t >= t_fin, &ln, &ex);
                if (ar < 0) {
                    retro = 0; lenta = 0; v_fin_perdida = perc.is_lost; v_finoff = env.off;
                    a = bif_call(&bif, &pol, &perc);
                } else {
                    a = ar; lenta = ln; t_fin += ex;
                }
            } else {
                a = bif_call(&bif, &pol, &perc);
            }
        }
        int d_n = ACC_D(a), g_n = ACC_G(a);
        if (!pre && !pendiente && espera_giro && d_ant != 0 && d_n != d_ant && (!PAUSA_SOLO_LADO || g_n != g_ant))
            pre = espera_giro;
        int cmd_d, cmd_g;
        if (pre) {
            cmd_d = 0; cmd_g = g_n; pre -= 1; g_ant = g_n; pasos_pausa += 1;
            if (!pre) pendiente = 1;
        } else {
            cmd_d = d_n; cmd_g = g_n; d_ant = d_n; g_ant = g_n; pendiente = 0;
        }
        if (retro) {                                 // continuidad de la reversa del verde (órdenes)
            v_pasos += 1;
            if (cmd_d < 0) { v_seg += 1; if (v_seg > v_smax) v_smax = v_seg; v_tramos += v_seg == 1; }
            else if (cmd_d > 0) { v_seg = 0; v_adel += 1; }
        }
        int d, g;
        if (retardo) { d = q_d; g = q_g; q_d = cmd_d; q_g = cmd_g; }
        else { d = cmd_d; g = cmd_g; }
        // dirección
        double objetivo = (double)g * (g >= 0 ? dmax : dmax_der);
        double vel = dmax / (g != 0 ? t_tope : t_centro);
        delta += dmax2(-vel * DT, dmin2(vel * DT, objetivo - delta));
        // tracción
        if (d != d_cmd_ant) {
            pegado = 0; n_pegado = 0;
            if (d != 0 && fabs(v_real) < 0.03 && g != 0 && rnd(&rng) < f_pega) pegado = 1;
        }
        d_cmd_ant = d;
        if (pegado) {
            n_pegado += 1;
            if (n_pegado >= 8) { pegado = 0; n_pegado = 0; d_cmd_ant = 0; }
        }
        double v_ped;
        if (d == 0 || pegado) v_ped = 0.0;
        else {
            double base_v = (double)d * (d > 0 ? v_ad : v_at * ((lenta && retro) ? 0.8 : 1.0));
            v_ped = base_v * (1 + gauss(&rng, 0.0, f_friccion));
        }
        if (retro) {
            v_offmax = dmax2(v_offmax, env.off); v_atras += d < 0; v_salio |= env.off > OFF_MAX;
        }
        v_real += (v_ped - v_real) * (1 - exp(-DT / tau));
        if (d == 0) v_real *= FRENO;
        env.x += v_real * cos(env.th) * DT; env.y += v_real * sin(env.th) * DT;
        double golpe = gauss(&rng, 0.0, f_golpe);
        if (rnd(&rng) < f_golpe_grande) {
            int ch = choice_pm1(&rng);
            double u = 2.0 + 3.0 * rnd(&rng);
            golpe += (double)ch * u;
        }
        env.th += v_real / LARGO_EJES * tan(delta) * DT * patina + golpe * DEG2RAD * dmin2(1.0, fabs(v_real) / 0.3);
        // leer()
        double l, r;
        {
            double dy = gauss(&rng, 0.0, f_corre);
            double x0 = env.x, y0 = env.y;
            env.x -= dy * sin(env.th); env.y += dy * cos(env.th);
            sense(&env, &l, &r);
            env.x = x0; env.y = y0;
            double s_ = (double)env.idx * DS;
            double w = 0.5 + 0.25 * sin(6.28 * s_ / largo0 + fase0) + 0.25 * sin(6.28 * s_ / largo1 + fase1);
            double b = calib * (1 - (1 - brillo_min) * w);
            double vl = l * b * (1 + gauss(&rng, 0.0, f_vibra)) + gauss(&rng, 0.0, 0.01);
            l = dmin2(1.0, dmax2(0.0, vl));
            double vr = r * b * (1 + gauss(&rng, 0.0, f_vibra)) + gauss(&rng, 0.0, 0.01);
            r = dmin2(1.0, dmax2(0.0, vr));
        }
        if (!pre && !pendiente) perc_actualizar(&perc, l, r, a);
        t += 1;
        // bifurcaciones
        int aviso = 0;
        for (int k = 0; k < nbif; k++) {
            if (!bif_avisada[k] && env.idx >= I[SI_BIF_AVISO + k]) {
                bif_avisada[k] = 1; aviso = I[SI_BIF_LADO + k];
                // sim_realista._llegada: 0 perdido, 1 un sensor sobre la cinta, 2 los dos; rama; pasos desde la división
                lleg_e[k] = perc.is_lost ? 0 : ((perc.l >= 0.5 && perc.r >= 0.5) ? 2 : 1);
                lleg_r[k] = env.rama; lleg_p[k] = env.idx - I[SI_BIF_I0 + k]; k_av = k;
            }
            if (bif_tomada[k] == 0 && env.idx >= I[SI_BIF_IM + k]) bif_tomada[k] = env.rama;
        }
        if (aviso != 0) {
            bif_avisar(&bif, aviso);
            if (PARAR_AVISO) v_real = 0.0;          // la Pi frena al contar el amarillo y pregunta la rama
            if (F[SF_TORCER] != 0) {                 // sim_realista._torcer: llega inclinado / corrido de lado
                double sx = env.x + SX * cos(env.th), sy = env.y + SX * sin(env.th);
                double th = env.th + F[SF_GIRO] * DEG2RAD;
                sx -= F[SF_CORRIDO] * sin(th); sy += F[SF_CORRIDO] * cos(th);
                env.x = sx - SX * cos(th); env.y = sy - SX * sin(th); env.th = th;
            }
            {                                         // sim_realista._angulo_decimas
                double dd = env.th - F[SF_THT + k_av];
                while (dd > PI_) dd -= 2.0 * PI_;
                while (dd <= -PI_) dd += 2.0 * PI_;
                lleg_a[k_av] = (int)floor(dd * RAD2DEG * 10 + 0.5);
            }
        }
        // métricas
        int atras = d < 0;
        rev += atras;
        pasos_man += man; rev_man += atras && man;
        if (seguidas && !atras) {
            n_rev += 1; pasos_rev += seguidas; rev16 += seguidas >= 16;
            if (ini_man) { n_rev_man += 1; rev16_man += seguidas >= 16; }
        }
        if (atras && !seguidas) ini_man = man;
        seguidas = atras ? seguidas + 1 : 0;
        largas += seguidas == LARGA;
        if ((double)(env.idx - ref_idx) * DS >= 0.05) { ref_idx = env.idx; ref_t = t; }
        else if (t - ref_t >= 60) { atascos += 1; atascos_man += man; ref_idx = env.idx; ref_t = t; }
        int vis = !perc.is_lost;
        if (d > 0 && vis) seguir += 1;
        if (vis_prev && !vis) perdidas += 1;
        if (vis && e_prev_ok && fabs(e_prev) > 0.25 && fabs(perc.e) > 0.25 && e_prev * perc.e < 0) cruces += 1;
        if (vis) { e_prev = perc.e; e_prev_ok = 1; } else { e_prev_ok = 0; }
        vis_prev = vis;
        env.lost = vis ? 0 : env.lost + 1;
        if (env.idx >= env.N - 5) { done = 1; ok = 1; }
        else if (env.off > OFF_MAX || env.lost > LOST_MAX || t >= PASOS_MAX) done = 1;
    }
    int rama = 0;
    for (int k = 0; k < nbif; k++) if (bif_tomada[k] != 0 && bif_tomada[k] == I[SI_BIF_LADO + k]) rama += 1;
    int* o = out + tid * NOUT;
    o[O_OK] = ok; o[O_IDX] = env.idx; o[O_T] = t; o[O_REV] = rev; o[O_LARGAS] = largas; o[O_ATASCOS] = atascos;
    o[O_PERDIDAS] = perdidas; o[O_SEGUIR] = seguir; o[O_CRUCES] = cruces; o[O_RAMA] = rama; o[O_NREV] = n_rev;
    o[O_PASOS_REV] = pasos_rev; o[O_REV16] = rev16; o[O_DESBORDE] = bif.desborde;
    o[O_VERDE] = v_activa; o[O_VERDE + 1] = v_t0; o[O_VERDE + 2] = v_pasos; o[O_VERDE + 3] = v_smax;
    o[O_VERDE + 4] = v_adel; o[O_VERDE + 5] = v_tramos; o[O_VERDE + 6] = v_atras; o[O_VERDE + 7] = v_salio;
    o[O_VERDE + 8] = v_fin_perdida; o[O_VERDE + 9] = (int)rint(v_offmax * 1e6); o[O_VERDE + 10] = (int)rint(v_finoff * 1e6);
    o[O_VERDE + 11] = VERDE_MODO ? rv.desborde : 0;
    o[O_MAN] = pasos_man; o[O_MAN + 1] = rev_man; o[O_MAN + 2] = n_rev_man; o[O_MAN + 3] = rev16_man;
    o[O_MAN + 4] = atascos_man; o[O_MAN + 5] = pasos_pausa;
    for (int k = 0; k < MAXB; k++) {
        o[O_TOMADA + k] = bif_tomada[k];
        o[O_LLEGADA + 4 * k] = lleg_e[k]; o[O_LLEGADA + 4 * k + 1] = lleg_r[k]; o[O_LLEGADA + 4 * k + 2] = lleg_p[k];
        o[O_LLEGADA + 4 * k + 3] = lleg_a[k];
    }
}
