# Vision triage evaluation

Model `qwen3-vl:8b-instruct`, run 2026-11-28T13:36:13. Median 14.2 s per image on this laptop.

## A. Triage vs OSM rating (87 rated places with a usable Mapillary image)

| OSM \ AI bucket | steps_visible | needs_human | looks_level | no_usable_view | total |
|---|---|---|---|---|---|
| yes | 1 | 0 | 0 | 28 | 29 |
| limited | 2 | 0 | 0 | 26 | 28 |
| no | 1 | 0 | 0 | 29 | 30 |

| metric | value |
|---|---|
| Abstention (no usable view → volunteer mission) | 95% (83/87, 95% CI 89-98%) |
| Precision: 'steps visible' is really limited/no | 75% (3/4, 95% CI 30-95%) |
|   base rate of limited/no among answered places | 75% (3/4, 95% CI 30-95%) |
| Precision: suggested 'no' is really 'no' | 33% (1/3, 95% CI 6-79%) |
| Recall: OSM 'no' places caught as 'steps visible' | 100% (1/1, 95% CI 21-100%) |
| 'Looks level' is really 'yes' | n/a |
| 'Looks level' but OSM says 'no' (why green needs a human) | n/a |
| Green/yellow confusion: OSM 'limited' seen as level | 0% (0/2, 95% CI 0-66%) |
| OSM 'yes' wrongly seen as steps | 100% (1/1, 95% CI 21-100%) |

## C. Does a stricter photo filter help?

| photo judged | places | abstention | 'steps visible' precision |
|---|---|---|---|
| close & straight (≤12 m, ±30°) | 20 | 100% (20/20, 95% CI 84-100%) | n/a |
| everything else | 67 | 94% (63/67, 95% CI 86-98%) | 75% (3/4, 95% CI 30-95%) |

## B. Model vs blind human labels (87 labelled photos, 84 also judged by the model)

| human \ model entrance | clear | partial | none |
|---|---|---|---|
| clear | 4 | 12 | 51 |
| partial | 0 | 5 | 11 |
| none | 0 | 0 | 1 |

| metric | value |
|---|---|
| Model says 'entrance clear' and human agrees | 100% (4/4, 95% CI 51-100%) |
| Human says clear, model also finds it | 6% (4/67, 95% CI 2-14%) |
| Step rating agrees (both see the entrance) | 50% (2/4, 95% CI 15-85%) |
| Human can rate from the photo at all | 97% (84/87, 95% CI 90-99%) |
| Human photo rating agrees with OSM (ceiling) | 36% (30/84, 95% CI 26-46%) |
