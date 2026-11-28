// Places WITH a wheelchair rating (yes/limited/no). Paste into https://overpass-turbo.eu, Run, then Export > GeoJSON.
[out:json][timeout:120];
{{geocodeArea:München}}->.m;
(
  nwr["amenity"~"^(restaurant|cafe|fast_food|bar|pub|pharmacy|doctors|dentist|clinic|hospital|bank|post_office|library|townhall|cinema|theatre|school|university|kindergarten|community_centre|toilets)$"][wheelchair](area.m);
  nwr["shop"][wheelchair](area.m);
);
out center;
