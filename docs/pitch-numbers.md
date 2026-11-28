# Numbers for the pitch (Sat 28 Nov, 18:15)

Every number here was measured today on our own data. Where a number is small or soft, it says so.
Details and method: `data/eval/eval_report_sources_models.md`.

## The headline

| Say this | Number | Where it comes from |
|---|---|---|
| Places in our Munich sample without any wheelchair rating | **300** | random sample of the 7,702 unrated places in Munich |
| ... that have at least one usable street photo | **214** (71%) | Google Street View, Mapillary (incl. 360° crops), Panoramax |
| ... for which the AI drafted a rating from those photos | **49** (16% of all, 23% of those with a photo) | Claude Opus 5.5, 699 photos |
| ... that need a photo taken at the door | **247** (82%) | 86 have no photo, for 161 the AI says the photo does not show the doorstep |
| AI drafts that a human still has to confirm | **all of them** | the AI never publishes a rating |

Of the 49 drafts: 29 "no step seen", 8 "one step", 12 "not accessible".

## How good are the drafts? (87 places that already have a rating in OSM)

| | Answered | Agrees with OSM | Called accessible, OSM says no |
|---|---|---|---|
| Claude Opus 5.5, Google photos | 27 of 87 | 16 (59%) | 1 |
| Claude Opus 5.5, open photos | 15 of 87 | 8 (53%) | 1 |
| **Claude Opus 5.5, both together** | **35 of 87 (40%)** | **23 (66%)** | **1** |
| OpenAI gpt-6.2-sol, both together | 38 of 87 (44%) | 22 (58%) | 0 |
| Local model qwen3-vl 8b, Google photos | 32 of 87 | 11 (34%) | 0 |
| Local model qwen3.8 27b, Google photos | 23 of 87 | 4 (17%) | 2 |
| A person guessing from the old street photos | 84 of 87 | 30 (36%) | 19 |

- On 100 further rated places with one Google photo each, Opus and gpt-6.2-sol both answered 19; Opus agreed with OSM in 14, gpt-6.2-sol in 12; neither called a place with steps accessible.
- Opus and gpt-6.2-sol are equally good within what this test can show; gpt-6.2-sol costs about a third per photo.
- When Opus reports steps (20 places), OSM agrees in 15 (75%). When it sees a level door (15 places), OSM says `yes` in 11 (73%).
- The small local models are no better than guessing on street photos. Opus tells level from steps.
- OSM rates the whole place, a photo shows one door (Eataly has three steps at the main entrance and is rated `yes`). Agreement with OSM is a lower bound.
- 87 places is a small test: a handful of places moves a percentage by several points.

## With a photo taken at the door

| Model | Answered | Right | Invented a step at a level door |
|---|---|---|---|
| qwen3-vl 8b, local | 12 of 12 | 9 | 2 |
| qwen3.8 27b, local | 10 of 12 | 9 | 0 |

12 entrance photos from Wikimedia Commons. Every place with steps was caught by both models, and neither
called a door with steps accessible. Claude Opus 5.5 judged the few door photos we uploaded by hand
correctly in 2 to 5 seconds, but we did not run it on all 12.

## Speed and cost

| | Per photo |
|---|---|
| Claude Opus 5.5 through the API | about 3 s, about 1.3 US cents |
| OpenAI gpt-6.2-sol through the API | 2 to 11 s, about 0.4 US cents |
| Local, qwen3-vl 8b on a MacBook | 8 to 11 s, free |
| Local, qwen3.8 27b on a MacBook | 22 to 30 s, free |

All API runs today: about 1,115 photos for about 15 US dollars.

## What we do not have a number for

- How fast a person reviews with the keyboard shortcuts. The counter in review mode shows it live; we have not timed a real session.
- Costs of ramps. The ranges in the Measures view are placeholders.
- Playgrounds: sample data only.
