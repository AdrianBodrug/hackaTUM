// Background layer: every place in Munich that OpenStreetMap knows, with its wheelchair tag if it has one.
// Built by ui/scripts/build_osm_layer.py into public/osm/places.json. Read-only: nothing is written back.

import type { Rating } from '../data/types';

export interface OsmPlace {
  id: string; // "node/123"
  name: string | null;
  key: 'amenity' | 'shop';
  category: string;
  lat: number;
  lon: number;
  /** wheelchair=* in OSM. null = not tagged yet. */
  wheelchair: Rating | null;
  toiletsWheelchair: Rating | null;
  description: string | null;
  address: string | null;
  /** Lower-case name for search, computed once. */
  search: string;
}

export interface OsmLayer {
  places: OsmPlace[];
  osmTimestamp: string | null;
  attribution: string;
}

interface OsmFile {
  schema_version: 1;
  osm_timestamp?: string | null;
  attribution?: string;
  fields: string[];
  places: unknown[][];
}

const URL_ = import.meta.env.VITE_OSM_URL ?? 'osm/places.json';

export async function loadOsmLayer(url = URL_): Promise<OsmLayer> {
  const href = new URL(url, document.baseURI).href;
  const response = await fetch(href);
  if (!response.ok) throw new Error(`Could not load the OpenStreetMap layer from ${href} (HTTP ${response.status}).`);
  const file = (await response.json()) as OsmFile;
  const at = (name: string) => file.fields.indexOf(name);
  const i = {
    id: at('id'), name: at('name'), key: at('key'), category: at('category'), lat: at('lat'), lon: at('lon'),
    wheelchair: at('wheelchair'), toilets: at('toilets_wheelchair'), description: at('description'), address: at('address'),
  };
  const get = <T,>(row: unknown[], index: number) => (index >= 0 ? (row[index] as T) : null);
  const places = file.places.map((row): OsmPlace => {
    const name = get<string>(row, i.name);
    return {
      id: row[i.id] as string,
      name,
      key: row[i.key] as 'amenity' | 'shop',
      category: row[i.category] as string,
      lat: row[i.lat] as number,
      lon: row[i.lon] as number,
      wheelchair: get<Rating>(row, i.wheelchair),
      toiletsWheelchair: get<Rating>(row, i.toilets),
      description: get<string>(row, i.description),
      address: get<string>(row, i.address),
      search: (name ?? '').toLowerCase(),
    };
  });
  return { places, osmTimestamp: file.osm_timestamp ?? null, attribution: file.attribution ?? '© OpenStreetMap contributors' };
}
