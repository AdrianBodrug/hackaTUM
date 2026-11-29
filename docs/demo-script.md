# RampUp demo walk-through (about 3 minutes)

Two browser tabs, both prepared before the pitch:

- **Tab A, real data:** the Munich sample with real photos and real AI answers.
- **Tab B, mock data:** 30 places in Maxvorstadt with invented answers, where every view has content.

The start commands are at the end of this page.

## The story in five steps (plus sign-in and an optional sixth)

| # | Tab | Do this | Say this |
|---|---|---|---|
| 0 | A | The app opens on the sign-in screen. Type any email and any password, press Enter. Do the same in tab B before the pitch. | "Each organisation works in its own workspace." (It is a demo sign-in: it accepts anything and sends nothing. Say so if asked.) |
| 1 | A | Show the map and the numbers at the top. | "These are places in Munich that have no wheelchair rating on Wheelmap. We want to pre-label them, and a human always has the last word." |
| 2 | A | Click **Start review**. Confirm one place with `C`, correct one with `1` `2` `3`. Point at the photo, the steps and the AI's reasoning. | "The AI looks at a street photo and drafts an answer. The reviewer needs one key per place. The counter shows how fast that goes." |
| 3 | A | Open a place marked **Needs a photo at the door**. Point at the number "Need a photo at the door". | "Street photos often do not show the doorstep: a parked car is in the way, or the door is too far. Our AI says so instead of guessing. That is most places, and we know exactly which ones." |
| 4 | A or B | Open **Door photos**. Show "12 of 12 judged". Then **Choose or take a photo** and upload a photo of a door taken beforehand (or take one of the room's door). | "With a photo taken in front of the door, the same AI answers in a few seconds. So the app sends a volunteer to exactly the places where that photo is missing." |
| 5 | B | Open **Measures**, drag the budget slider. Then **Needs a photo** with **Use demo location**. | "From the confirmed entrance profiles we rank what a city or a donor could fix first. The cost ranges here are placeholders." |
| 6 | A or B | Optional, if there is time: open **Uploads**, choose two photos, set one position with **Pick on map**, add them. | "An organisation can also bring its own photos, one by one or as a table with positions and ratings it already knows. They become new places to review." |
| 7 | A | Optional: click **Send to OpenStreetMap**. Show the list of what would be sent and the line "Test server". Press Send only if the sandbox token is set up. | "This is the last step: what a human confirmed goes to OpenStreetMap as one changeset. Today it goes to OSM's test server. For the real map, the community's import rules come first." |

## If something fails

- **No internet or the map stays grey:** the list on the left still works; keep going with the list and the detail panel. Better: play the recorded walk-through, [`docs/demo/demo-walkthrough.mp4`](demo/demo-walkthrough.mp4) (40 seconds, with captions, recorded on the real Munich data).
- **The upload is slow (about 30 s instead of 3 s):** the API account has no credit or there is no network, and the service is using the local model instead. Keep talking, or show the 12 prepared door photos in **Door photos**.
- **The upload answers with an error:** the door-photo service is not running. Show the 12 prepared door photos instead.
- **The sign-in screen is in the way or its map stays blank:** the form works without the map behind it. To skip the screen altogether, start the UI with `VITE_LOGIN=off`.
- **Old reviews show up:** open the tab in a private window; reviews are stored per browser.

## What not to claim

- The AI does not rate places on its own. Every answer is a draft until a human confirms it.
- Agreement with OpenStreetMap is a lower bound: OSM rates the whole place, a photo shows one door.
- Cost ranges and category weights in **Measures** are placeholders. The playgrounds are sample data.

## Start commands

```bash
# Tab B, mock data
cd ui && npm install && npm run dev                      # http://localhost:5173

# Tab A, real data: join photos and AI answers, then build and serve
python3 ui/scripts/build_results.py data/vlm_ready <predictions.jsonl> --out ui/public/data --area "München"
python3 ui/scripts/build_results.py data/eval/control data/predictions/control_v2.jsonl --out ui/public/data --name control
cp ui/public/mock/playgrounds.json ui/public/data/ && cp ui/public/mock/images/playground.svg ui/public/data/images/
cd ui && VITE_RESULTS_URL=data/results.json npm run build && npx vite preview --port 5180

# Door-photo check (needed for the live upload in step 4)
set -a; source .env; set +a && python vision/judge_server.py
```
