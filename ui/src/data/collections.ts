// Where a named collection (a second dataset in the results.json format) is loaded from, when it is
// not simply `<name>.json` next to results.json. The uploads collection, for example, is served by
// the local photo service.

interface CollectionLocation {
  url: string;
  /** true = if it cannot be loaded, the view opens empty instead of showing an error. */
  optional: boolean;
}

const locations = new Map<string, CollectionLocation>();

export function registerCollectionUrl(name: string, url: string, optional = false): void {
  locations.set(name, { url, optional });
}

export function collectionLocation(name: string): CollectionLocation | undefined {
  return locations.get(name);
}
