import { registerProfileType, type ProfileType } from '../../config/profileTypes';

// =====================================================================================
// PLACEHOLDER FIELDS. These five fields are stand-ins invented for the preview.
// They will be replaced by the published playground checklist once it is available.
// Do not treat them as an agreed standard. The sample data in mock/playgrounds.json
// uses the same keys (see docs/data-contract.md, "Optional additions for the extensions").
// =====================================================================================
export const PLAYGROUND_PROFILE: ProfileType = {
  id: 'playground',
  subject: 'playground',
  placeholder: true,
  notVisibleLabel: 'Playground not visible',
  noPhotoText: 'No street-level photo shows this playground. A volunteer needs to visit.',
  fields: [
    {
      key: 'surface',
      label: 'Rollable surface',
      kind: 'enum',
      options: {
        paved: 'Paved (rollable)',
        rubber: 'Rubber safety floor (rollable)',
        sand: 'Sand (not rollable)',
        gravel: 'Gravel (hard to roll on)',
        woodchips: 'Wood chips (hard to roll on)',
      },
    },
    { key: 'path_step_free', label: 'Step-free access path', kind: 'boolean' },
    { key: 'equipment_wheelchair_usable', label: 'Equipment usable from a wheelchair', kind: 'boolean' },
    {
      key: 'gate_width_class',
      label: 'Gate width',
      kind: 'enum',
      options: { narrow: 'Narrow (under 80 cm)', standard: 'Standard (80 to 90 cm)', wide: 'Wide (over 90 cm)', unclear: 'Unclear' },
    },
    { key: 'seating', label: 'Seating', kind: 'boolean' },
  ],
};

registerProfileType(PLAYGROUND_PROFILE);
