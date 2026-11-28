// Smoke check: the build exists and the mock it ships can be read. Run with `npm run smoke`.
import { existsSync, readFileSync } from 'node:fs';

const fail = (message) => {
  console.error(`smoke check FAILED: ${message}`);
  process.exit(1);
};

if (!existsSync('dist/index.html')) fail('dist/index.html is missing');
const file = JSON.parse(readFileSync('dist/mock/results.json', 'utf8'));
if (file.schema_version !== 1 || !Array.isArray(file.pois) || file.pois.length === 0) fail('mock has no POIs');
for (const poi of file.pois) {
  for (const key of ['poi_id', 'name', 'category', 'lat', 'lon', 'candidates']) {
    if (poi[key] === undefined) fail(`${poi.poi_id ?? '?'} has no ${key}`);
  }
  for (const c of poi.candidates) {
    if (c.local_image_path && !existsSync(`dist/mock/${c.local_image_path}`)) fail(`missing image ${c.local_image_path}`);
  }
}
console.log(`smoke check ok: build present, mock has ${file.pois.length} POIs, all images found`);
