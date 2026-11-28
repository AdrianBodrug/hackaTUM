/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_DATA_SOURCE?: 'static' | 'rest';
  readonly VITE_RESULTS_URL?: string;
  readonly VITE_API_URL?: string;
  readonly VITE_TILE_URL?: string;
  readonly VITE_MAP_STYLE?: string;
  readonly VITE_EXTENSIONS?: 'off';
  readonly VITE_OSM_URL?: string;
  readonly VITE_JUDGE_URL?: string;
  readonly VITE_LOGIN?: 'off';
}
