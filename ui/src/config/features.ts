// One switch per extension. The core review app must run with all of them off.
// VITE_EXTENSIONS=off in .env.local switches every extension off at once.
const allOff = import.meta.env.VITE_EXTENSIONS === 'off';

export const FEATURES = {
  /** Improvement measures ranked by benefit per euro under a budget. */
  measures: !allOff && true,
  /** Second checklist type: playgrounds. Preview with sample data. */
  playgrounds: !allOff && true,
  /** Nearby places that still need a photo or tags. */
  nearby: !allOff && true,
  /** Control set: the same model on photos taken in front of the door. Real AI answers. */
  doorPhotos: !allOff && true,
  /** Upload a door photo and get an AI draft. Needs vision/judge_server.py; without it the UI shows plain instructions. */
  photoCheck: !allOff && true,
  /** An organisation uploads its own photos as new places. Needs vision/judge_server.py. */
  uploads: !allOff && true,
  /** "Send to OpenStreetMap": hands human-made reviews to OSM's sandbox (test server). Needs vision/judge_server.py. */
  osmBridge: !allOff && true,
  /** Demo sign-in screen before the app (accepts anything, sends nothing). VITE_LOGIN=off skips it. */
  login: !allOff && import.meta.env.VITE_LOGIN !== 'off',
};
