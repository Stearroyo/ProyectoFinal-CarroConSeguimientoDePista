# Optimización del conductor predictivo

2000 + 330 candidatos; validación en 600 pistas nuevas con física sorteada (inercia (0.1, 0.35) s, giro derecho x(0.6, 1.0), sensor (0.004, 0.009) m...). Tiempo: 2782 s.

| Conductor | Puntaje | Completadas | Avance | Pasos al completar | foto | curvas | esquinas | mixta |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MEJOR | 1.115 | 92% | 96% | 923 | 100% | 100% | 66% | 88% |
| finalista | 1.0902 | 89% | 94% | 851 | 99% | 92% | 61% | 86% |
| finalista | 1.0878 | 89% | 95% | 948 | 99% | 96% | 61% | 83% |
| finalista | 1.0782 | 88% | 94% | 929 | 98% | 93% | 58% | 85% |
| finalista | 1.074 | 88% | 93% | 895 | 99% | 93% | 62% | 71% |
| finalista | 1.073 | 87% | 92% | 814 | 96% | 93% | 60% | 83% |
| finalista | 1.0666 | 86% | 92% | 806 | 94% | 94% | 58% | 81% |
| finalista | 1.0656 | 86% | 93% | 840 | 96% | 89% | 60% | 80% |
| ACTUAL | 0.9534 | 78% | 90% | 1292 | 92% | 82% | 47% | 63% |

Parámetros del mejor (pasos de 50 ms):

```
{
 "u_e": 0.215,
 "umbral": 0.458,
 "kd": 0.3,
 "busqueda": 4,
 "pasos_agudo": 1,
 "pasos_tope": 5,
 "hueco": 1,
 "voltear": 19,
 "prep": 1,
 "prep_max": 4,
 "escalar": 3,
 "rev_fuerte": 6,
 "girar_fuerte": 4,
 "max_reversa": 35,
 "salir_otro": 3,
 "max_girar": 40,
 "min_reversa": 2,
 "min_girar": 1,
 "extra_reversa": 1,
 "salir_girar": 1
}
```

Parámetros del actual:

```
{
 "u_e": 0.1,
 "umbral": 0.5,
 "kd": 0.0,
 "busqueda": 3,
 "pasos_agudo": 2,
 "pasos_tope": 2,
 "hueco": 2,
 "voltear": 11,
 "prep": 1,
 "prep_max": 2,
 "escalar": 2,
 "rev_fuerte": 5,
 "girar_fuerte": 8,
 "max_reversa": 40,
 "salir_otro": 1,
 "max_girar": 60,
 "min_reversa": 0,
 "min_girar": 0,
 "extra_reversa": 0,
 "salir_girar": 0
}
```