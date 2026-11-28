# Vision triage evaluation

Model `qwen3-vl:8b-instruct`, run 2026-11-28T13:50:12. Median 28.9 s per image on this laptop.

## A. Triage vs OSM rating (12 rated places with a usable Mapillary image)

| OSM \ AI bucket | steps_visible | needs_human | looks_level | no_usable_view | total |
|---|---|---|---|---|---|
| yes | 2 | 0 | 3 | 0 | 5 |
| limited | 1 | 0 | 0 | 0 | 1 |
| no | 6 | 0 | 0 | 0 | 6 |

| metric | value |
|---|---|
| Abstention (no usable view → volunteer mission) | 0% (0/12, 95% CI 0-24%) |
| Precision: 'steps visible' is really limited/no | 78% (7/9, 95% CI 45-94%) |
|   base rate of limited/no among answered places | 58% (7/12, 95% CI 32-81%) |
| Precision: suggested 'no' is really 'no' | 100% (5/5, 95% CI 57-100%) |
| Recall: OSM 'no' places caught as 'steps visible' | 100% (6/6, 95% CI 61-100%) |
| 'Looks level' is really 'yes' | 100% (3/3, 95% CI 44-100%) |
| 'Looks level' but OSM says 'no' (why green needs a human) | 0% (0/3, 95% CI 0-56%) |
| Green/yellow confusion: OSM 'limited' seen as level | 0% (0/1, 95% CI 0-79%) |
| OSM 'yes' wrongly seen as steps | 40% (2/5, 95% CI 12-77%) |

## C. Does a stricter photo filter help?

| photo judged | places | abstention | 'steps visible' precision |
|---|---|---|---|
| close & straight (≤12 m, ±30°) | 0 | n/a | n/a |
| everything else | 12 | 0% (0/12, 95% CI 0-24%) | 78% (7/9, 95% CI 45-94%) |
