import { PhotoCheck } from '../../components/PhotoCheck';
import { FEATURES } from '../../config/features';
import type { Extension, ExtensionPanelProps } from '../registry';

/**
 * The positive control: entrance photos taken in front of the door (Wikimedia Commons), judged with
 * the same prompt as the street photos. It shows what the AI can do once a
 * volunteer supplies the photo that "Needs a photo" asks for. Real AI answers, not mock data.
 */
function DoorPhotosPanel({ pois }: ExtensionPanelProps) {
  const models = [...new Set(pois.map((p) => p.ai?.model).filter(Boolean))].join(', ');
  const judged = pois.filter((p) => p.ai && p.ai.rating !== 'unclear');
  const withReference = judged.filter((p) => p.ground_truth_wheelchair !== null);
  const right = withReference.filter((p) => p.ai?.rating === p.ground_truth_wheelchair).length;
  // The worst mistake: the AI says accessible where the reference says there are steps.
  const falseGreen = withReference.filter((p) => p.ai?.rating === 'yes' && p.ground_truth_wheelchair !== 'yes').length;
  return (
    <section className="door-photos" aria-labelledby="door-photos-heading">
      <h2 id="door-photos-heading">Photos taken at the door</h2>
      <p className="small">
        {pois.length} entrance photos from Wikimedia Commons, taken in front of the door. The same questions as for
        the street photos, answered by {models || 'the AI'}. These are real AI answers.
      </p>
      <ul className="small">
        <li>
          Entrance judged: <strong>{judged.length} of {pois.length}</strong>
        </li>
        <li>
          Rating matches the reference: <strong>{right} of {withReference.length}</strong>
        </li>
        <li>
          Said "accessible" where there are steps: <strong>{falseGreen}</strong>
        </li>
      </ul>
      <p className="small muted">
        These photos are not in Munich and have no map position, so the map stays empty in this view.
      </p>
      {FEATURES.photoCheck && (
        <div className="door-photos__try">
          <h3>Try it with your own photo</h3>
          <p className="small">Take a photo in front of any door, with the ground in front of it in the picture.</p>
          <PhotoCheck />
        </div>
      )}
    </section>
  );
}

export const doorPhotosExtension: Extension = {
  id: 'doorphotos',
  label: 'Door photos',
  enabled: FEATURES.doorPhotos,
  notice: 'Real AI answers on photos taken at the door',
  collection: 'control',
  Panel: DoorPhotosPanel,
};
