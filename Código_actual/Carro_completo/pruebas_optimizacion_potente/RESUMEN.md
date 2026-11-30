# Optimización del conductor predictivo

Perfil de física: logs2. 3000 + 440 + 180 candidatos; validación en 800 pistas nuevas con física sorteada (inercia (0.15, 0.4) s, giro derecho x(0.4, 0.85), sensor (0.005, 0.01) m...). Tiempo: 4109 s.

| Conductor | Puntaje | Completadas | Avance | Pasos al completar | foto | curvas | esquinas | mixta |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MEJOR | 1.0882 | 90% | 95% | 1003 | 99% | 98% | 61% | 84% |
| finalista | 1.0869 | 90% | 95% | 991 | 98% | 96% | 63% | 86% |
| finalista | 1.0866 | 90% | 95% | 1007 | 97% | 97% | 63% | 88% |
| finalista | 1.0834 | 89% | 95% | 1012 | 98% | 97% | 62% | 85% |
| finalista | 1.0833 | 89% | 95% | 1006 | 99% | 97% | 61% | 82% |
| finalista | 1.0809 | 89% | 95% | 1007 | 97% | 97% | 61% | 86% |
| finalista | 1.0803 | 90% | 95% | 1084 | 99% | 97% | 61% | 86% |
| ACTUAL | 1.079 | 90% | 95% | 1094 | 99% | 99% | 60% | 84% |
| finalista | 1.077 | 88% | 94% | 978 | 97% | 95% | 62% | 82% |
| finalista | 1.0677 | 88% | 94% | 1081 | 99% | 96% | 56% | 84% |
| finalista | 1.054 | 87% | 93% | 1007 | 97% | 94% | 59% | 71% |
| finalista | 1.0502 | 86% | 92% | 988 | 95% | 97% | 57% | 78% |
| finalista | 1.0498 | 86% | 92% | 986 | 94% | 93% | 61% | 78% |

Parámetros del mejor (pasos de 50 ms):

```
{
 "u_e": 0.23,
 "umbral": 0.458,
 "kd": 0.31,
 "busqueda": 5,
 "pasos_agudo": 1,
 "pasos_tope": 5,
 "hueco": 1,
 "voltear": 20,
 "prep": 1,
 "prep_max": 5,
 "escalar": 3,
 "rev_fuerte": 6,
 "girar_fuerte": 4,
 "max_reversa": 38,
 "salir_otro": 3,
 "max_girar": 36,
 "min_reversa": 2,
 "min_girar": 1,
 "extra_reversa": 1,
 "salir_girar": 1
}
```

Parámetros del actual:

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