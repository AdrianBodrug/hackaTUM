import { describe, expect, it } from 'vitest';
import { matchRows, parseTable, splitLine } from './table';

describe('table import', () => {
  it('reads a comma-separated table with quoted names', () => {
    const t = parseTable('filename,lat,lon,name,category,rating\nIMG_1.jpg,48.15,11.57,"Bäckerei Müller, Filiale 2",bakery,limited\n');
    expect(t.problems).toEqual([]);
    expect(t.rows[0]).toMatchObject({ line: 2, filename: 'IMG_1.jpg', lat: 48.15, lon: 11.57, name: 'Bäckerei Müller, Filiale 2', category: 'bakery', rating: 'limited', problems: [] });
  });

  it('reads a German export: semicolons, decimal commas, German headers and ratings', () => {
    const t = parseTable('﻿Datei;Breite;Länge;Name;Bewertung\r\nfoto1.jpg;48,1507;11,5744;Rote Tür;nein\r\nfoto2.jpg;;;Ohne Ort;ja\r\n');
    expect(t.rows.map((r) => [r.filename, r.lat, r.lon, r.rating])).toEqual([
      ['foto1.jpg', 48.1507, 11.5744, 'no'],
      ['foto2.jpg', null, null, 'yes'],
    ]);
  });

  it('reports rows it cannot use instead of guessing', () => {
    const t = parseTable('filename,lat,lon,rating\na.jpg,abc,11.5,maybe\n,48,11,\nb.jpg,95,11,yes\n');
    expect(t.rows[0].problems).toEqual(['position is not a valid number', 'rating "maybe" is not yes, limited or no']);
    expect(t.rows[0].lat).toBeNull();
    expect(t.rows[1].problems).toEqual(['no file name']);
    expect(t.rows[2].problems).toEqual(['position is not a valid number']); // latitude 95 does not exist
  });

  it('needs a file-name column', () => {
    expect(parseTable('lat,lon\n48,11\n').problems).toEqual(['No column with the photo file name. Call it "filename".']);
    expect(parseTable('filename\n').problems).toEqual(['The table needs a header line and at least one row.']);
  });

  it('matches rows to photos by file name, ignoring folders and case', () => {
    const { rows } = parseTable('filename,name\nphotos/IMG_1.JPG,One\nimg_3.jpg,Three\n');
    const m = matchRows(rows, ['img_1.jpg', 'img_2.jpg']);
    expect(m.matched.get('img_1.jpg')?.name).toBe('One');
    expect(m.photosWithoutRow).toEqual(['img_2.jpg']);
    expect(m.rowsWithoutPhoto.map((r) => r.filename)).toEqual(['img_3.jpg']);
  });

  it('keeps doubled quotes', () => {
    expect(splitLine('a,"say ""hi""",c', ',')).toEqual(['a', 'say "hi"', 'c']);
  });
});
