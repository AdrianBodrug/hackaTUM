// Reading the table an organisation exports from its own records: one row per photo.
// Pure functions, no DOM.

import type { Rating } from '../../data/types';

export interface TableRow {
  /** Line in the file, counting the header as line 1. */
  line: number;
  filename: string;
  lat: number | null;
  lon: number | null;
  name: string;
  category: string;
  rating: Rating | null;
  problems: string[];
}

export interface Table {
  rows: TableRow[];
  /** Problems with the file as a whole, e.g. no file-name column. */
  problems: string[];
}

/** Accepted column names (lower case), English and German. */
const COLUMNS: Record<'filename' | 'lat' | 'lon' | 'name' | 'category' | 'rating', string[]> = {
  filename: ['filename', 'file', 'photo', 'image', 'datei', 'dateiname', 'bild', 'foto'],
  lat: ['lat', 'latitude', 'breite', 'breitengrad', 'y'],
  lon: ['lon', 'lng', 'long', 'longitude', 'laenge', 'länge', 'laengengrad', 'längengrad', 'x'],
  name: ['name', 'place', 'ort', 'title', 'titel'],
  category: ['category', 'type', 'kategorie', 'typ', 'art'],
  rating: ['rating', 'wheelchair', 'label', 'bewertung', 'rollstuhl'],
};

const RATINGS: Record<string, Rating> = {
  yes: 'yes', ja: 'yes', accessible: 'yes', barrierefrei: 'yes', true: 'yes', '1': 'yes',
  limited: 'limited', partly: 'limited', partial: 'limited', teilweise: 'limited', eingeschraenkt: 'limited', eingeschränkt: 'limited',
  no: 'no', nein: 'no', false: 'no', '0': 'no', 'not accessible': 'no',
};

/** Splits one line into cells. Handles quotes ("a, b") and doubled quotes (""). */
export function splitLine(line: string, delimiter: string): string[] {
  const cells: string[] = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === delimiter) {
      cells.push(cell.trim());
      cell = '';
    } else cell += ch;
  }
  cells.push(cell.trim());
  return cells;
}

/** German spreadsheets export with ";" and decimal commas, others with "," or tabs. */
function delimiterOf(header: string): string {
  const count = (d: string) => header.split(d).length - 1;
  return [';', '\t', ','].reduce((best, d) => (count(d) > count(best) ? d : best), ',');
}

function coordinate(text: string, delimiter: string, limit: number): number | null {
  if (!text) return null;
  const value = Number(delimiter === ',' ? text : text.replace(',', '.'));
  return Number.isFinite(value) && Math.abs(value) <= limit ? value : null;
}

export function parseTable(text: string): Table {
  const lines = text.replace(/^﻿/, '').split(/\r?\n/).filter((l) => l.trim() !== '');
  if (lines.length < 2) return { rows: [], problems: ['The table needs a header line and at least one row.'] };
  const delimiter = delimiterOf(lines[0]);
  const header = splitLine(lines[0], delimiter).map((h) => h.toLowerCase());
  const at = (key: keyof typeof COLUMNS) => header.findIndex((h) => COLUMNS[key].includes(h));
  const col = { filename: at('filename'), lat: at('lat'), lon: at('lon'), name: at('name'), category: at('category'), rating: at('rating') };
  if (col.filename === -1) {
    return { rows: [], problems: ['No column with the photo file name. Call it "filename".'] };
  }
  const rows = lines.slice(1).map((line, i): TableRow => {
    const cells = splitLine(line, delimiter);
    const cell = (index: number) => (index === -1 ? '' : (cells[index] ?? ''));
    const problems: string[] = [];
    const lat = coordinate(cell(col.lat), delimiter, 90);
    const lon = coordinate(cell(col.lon), delimiter, 180);
    if ((cell(col.lat) && lat === null) || (cell(col.lon) && lon === null)) problems.push('position is not a valid number');
    const ratingText = cell(col.rating).toLowerCase();
    const rating = ratingText ? (RATINGS[ratingText] ?? null) : null;
    if (ratingText && !rating) problems.push(`rating "${cell(col.rating)}" is not yes, limited or no`);
    const filename = cell(col.filename);
    if (!filename) problems.push('no file name');
    return { line: i + 2, filename, lat: lat !== null && lon !== null ? lat : null, lon: lat !== null && lon !== null ? lon : null, name: cell(col.name), category: cell(col.category), rating, problems };
  });
  return { rows, problems: [] };
}

/** File names are compared without folders and without regard to upper and lower case. */
export const fileKey = (name: string) => name.replace(/^.*[\\/]/, '').toLowerCase();

/** Which row belongs to which photo. Rows and photos that find no partner are reported. */
export function matchRows(rows: TableRow[], photoNames: string[]) {
  const byName = new Map(rows.filter((r) => r.filename).map((r) => [fileKey(r.filename), r]));
  const matched = new Map<string, TableRow>();
  for (const name of photoNames) {
    const row = byName.get(fileKey(name));
    if (row) matched.set(name, row);
  }
  const used = new Set([...matched.values()]);
  return {
    matched,
    rowsWithoutPhoto: rows.filter((r) => r.filename && !used.has(r)),
    photosWithoutRow: photoNames.filter((n) => !matched.has(n)),
  };
}
