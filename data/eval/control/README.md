# Positive control: 12 entrance photos taken on purpose

Purpose: show that the vision model *can* judge steps when a photo is taken in front of the door
(what the volunteer app would collect), unlike drive-by Mapillary imagery.

- Source: Wikimedia Commons only. Licences, authors and file pages are in `control.json`
  (CC BY-SA 3.0/4.0, CC BY 4.0, GFDL 1.2). Attribute when shown.
- `expected` is a reviewer's visual judgment under Wheelmap's criteria (one step ≤ 7 cm = limited).
  control_08 was relabelled from limited to no (one step of 15-20 cm).
- `vlm_input_manifest.json` lets `vision/triage.py` run on the set like any pipeline output.

Result (qwen3-vl:8b-instruct, prompt v2): entrance seen 12/12, rating right 9/12, all 7 places with
steps flagged, 0 false greens. Errors: two level doors read as one small step (02, 07); one 15-20 cm
step read as low (08). Step height is the weak spot.
