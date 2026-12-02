# Conductor en la pista real (simulada)

Validación en 500 pistas nuevas. Tiempo: 3391 s.

| Conductor | Puntaje | Completa | Pasos | Reversa | Reversas largas/vuelta | Atascos/vuelta | Rama |
| --- | --- | --- | --- | --- | --- | --- | --- |
| finalista | 0.7424 | 90% | 712 | 36% | 0.34 | 0.92 | 46% |
| finalista | 0.7405 | 89% | 713 | 36% | 0.32 | 0.87 | 46% |
| finalista | 0.7395 | 89% | 708 | 36% | 0.31 | 0.9 | 47% |
| finalista | 0.7311 | 89% | 719 | 36% | 0.35 | 0.89 | 46% |
| finalista | 0.7303 | 89% | 723 | 36% | 0.34 | 0.91 | 47% |
| finalista | 0.7294 | 89% | 719 | 36% | 0.35 | 0.93 | 48% |
| finalista | 0.729 | 90% | 694 | 36% | 0.83 | 0.79 | 54% |
| finalista | 0.7281 | 90% | 719 | 36% | 0.34 | 0.97 | 47% |
| finalista | 0.728 | 88% | 720 | 36% | 0.34 | 0.89 | 45% |
| finalista | 0.7277 | 89% | 726 | 36% | 0.35 | 0.92 | 46% |
| finalista | 0.7263 | 89% | 720 | 36% | 0.33 | 0.94 | 45% |
| finalista | 0.7256 | 88% | 721 | 36% | 0.34 | 0.89 | 46% |
| finalista | 0.7253 | 89% | 722 | 37% | 0.71 | 0.85 | 59% |
| finalista | 0.7234 | 88% | 720 | 36% | 0.32 | 0.92 | 44% |
| finalista | 0.7232 | 88% | 719 | 36% | 0.7 | 0.88 | 58% |
| finalista | 0.7217 | 89% | 747 | 37% | 0.31 | 0.89 | 47% |
| finalista | 0.7201 | 89% | 741 | 37% | 0.34 | 0.91 | 46% |
| finalista | 0.7132 | 90% | 702 | 36% | 0.83 | 0.93 | 55% |
| finalista | 0.71 | 89% | 688 | 35% | 0.93 | 0.85 | 51% |
| finalista | 0.7096 | 89% | 688 | 35% | 0.93 | 0.85 | 51% |
| finalista | 0.6934 | 87% | 690 | 35% | 0.94 | 0.85 | 51% |
| ultimo negro | 0.6872 | 89% | 659 | 34% | 1.08 | 1.02 | 47% |
| ACTUAL | 0.6871 | 89% | 660 | 34% | 1.08 | 1.02 | 47% |
| semilla | 0.6871 | 89% | 660 | 34% | 1.08 | 1.02 | 47% |
| busca 6 | 0.685 | 91% | 680 | 35% | 1.09 | 1.03 | 50% |
| ultimo negro + busca 4 | 0.6511 | 90% | 733 | 37% | 1.06 | 1.04 | 49% |

Mejor:

```
{
 "u_e": 0.221,
 "umbral": 0.44,
 "kd": 0.43,
 "busqueda": 6,
 "pasos_agudo": 1,
 "pasos_tope": 4,
 "hueco": 3,
 "voltear": 8,
 "prep": 2,
 "prep_max": 1,
 "escalar": 4,
 "rev_fuerte": 2,
 "girar_fuerte": 7,
 "max_reversa": 17,
 "salir_otro": 3,
 "max_girar": 40,
 "min_reversa": 2,
 "min_girar": 1,
 "extra_reversa": 0,
 "salir_girar": 1,
 "lado_visto": 0,
 "otro_e": 0.289,
 "girar_visto": 6,
 "lado_cruce": 0.214,
 "atras_recto": 1,
 "pulso_e": 0.115,
 "pulso_n": 2,
 "contra_de": 0.167,
 "inercia": 3,
 "inercia_ad": 0,
 "ver_min": 0.425,
 "pico_min": 0.247,
 "escalar_crece": 2
}
```