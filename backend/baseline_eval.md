# Semantic matching evaluation

55 verified tutors from tests/fixtures/tutors_eval.json; 15 queries (5 learner types x EN/FR/Kreol).

## intfloat/multilingual-e5-base

Load 170.7 s · 120.4 ms per tutor text · 48 tutors with enough text

| Language | MRR | Recall@5 | nDCG@5 |
|---|---|---|---|
| en | 1.0 | 0.7 | 0.769 |
| fr | 0.867 | 0.62 | 0.651 |
| mfe | 0.564 | 0.36 | 0.366 |

Cross-language rank agreement (Spearman): EN-FR 0.892, EN-Kreol 0.577

Cosine: relevant 0.823, non-relevant 0.797, separation 0.027 -> SEMANTIC_SIM_FLOOR=0.796 SEMANTIC_SIM_CEIL=0.85

| Weight | nDCG@5 gain | Max #1 base-score loss | Top-5 positions changed |
|---|---|---|---|
| 0.0 | 0.0 | 0 | 0 |
| 0.1 | 0.012 | 0 | 2.12 |
| 0.15 | 0.043 | 8 | 3 |
| 0.2 | 0.061 | 8 | 3.25 |
| 0.25 | 0.061 | 8 | 3 |
| 0.3 | 0.064 | 8 | 3 |

Recommended SEMANTIC_WEIGHT: 0.2

Original vs hybrid top 5 at weight 0.2 (tutor_profile id, * = teaching approach matches the learner type, (base->hybrid score)):

| Scenario | Eligible | Original | Hybrid | Relevant in top 5 |
|---|---|---|---|---|
| mathematics secondary + visual | 16 | 34* (98->97), 19 (97->88), 31 (96->79), 27 (93->80), 14* (92->94) | 34* (98->97), 14* (92->94), 19 (97->88), 62* (79->83), 27 (93->80) | 2 -> 3 |
| mathematics a-level cambridge + visual | 8 | 38 (99->94), 19 (97->88), 21* (95->96), 14* (92->94), 53 (76->64) | 21* (95->96), 38 (99->94), 14* (92->94), 19 (97->88), 39 (65->72) | 2 -> 2 |
| mathematics secondary + patient | 16 | 34* (98->87), 19 (97->78), 31* (96->82), 27* (93->75), 14 (92->77) | 34* (98->87), 31* (96->82), 59 (91->80), 19 (97->78), 24 (91->78) | 3 -> 2 |
| science secondary + hands_on | 10 | 14 (92->74), 55 (80->64), 54 (73->58), 29 (68->58), 49 (64) | 14 (92->74), 55 (80->64), 49 (64), 54 (73->58), 29 (68->58) | 0 -> 0 |
| english secondary + discussion | 5 | 16* (99->93), 27 (93->76), 33* (89->80), 69 (79), 61 (67) | 16* (99->93), 33* (89->80), 69 (79), 27 (93->76), 61 (67) | 2 -> 2 |
| physics a-level + exam | 4 | 23* (99), 43* (98->83), 14 (92->80), 35* (76->72) | 23* (99), 43* (98->83), 14 (92->80), 35* (76->72) | 3 -> 3 |
| computer science university + hands_on | 4 | 22* (89->71), 41* (81->75), 15* (75->64), 70* (72->58) | 41* (81->75), 22* (89->71), 15* (75->64), 70* (72->58) | 4 -> 4 |
| chemistry secondary + exam | 5 | 54 (73->63), 29* (68->66), 1 (30->27), 30 (30->31), 56 (27) | 29* (68->66), 54 (73->63), 30 (30->31), 1 (30->27), 56 (27) | 1 -> 1 |
