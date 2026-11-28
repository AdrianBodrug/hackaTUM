import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { LoadedPoi } from '../data/source';
import { profileTypeOf } from '../config/profileTypes';
import type { Rating } from '../data/types';
import { KIND_LABEL, pinState } from '../rating';
import { FEATURES } from '../config/features';
import { confirmableRating, isReviewable, needsDoorPhoto } from '../review';
import { PhotoViewer } from './PhotoViewer';
import { Pin } from './Pin';
import { ProfileFacts } from './ProfileFacts';

interface Props {
  poi: LoadedPoi;
  mock: boolean;
  /** Show the keyboard shortcut next to each button (review mode). */
  showKeys?: boolean;
  /** Which way the reviewer is moving through the queue. The new place enters from that side. */
  direction?: 'forward' | 'back';
  onRate: (rating: Rating) => void;
  onNotVisible: () => void;
  onUndo: () => void;
  onClose: () => void;
  children?: ReactNode;
}

const RATINGS: Rating[] = ['yes', 'limited', 'no'];
const STATUS_TEXT = {
  confirmed: 'A human confirmed the AI rating',
  corrected: 'A human set this rating',
} as const;

const date = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : null;
/** Where a link leads, by its address. Photos and places can come from OSM, Mapillary or Commons. */
const PROVIDER_NAME: Record<string, string> = {
  mapillary: 'Mapillary',
  panoramax: 'Panoramax',
  kartaview: 'KartaView',
  wikimedia: 'Wikimedia Commons',
  google: 'Google Street View',
};

function source(url: string, provider?: string): string {
  if (provider && PROVIDER_NAME[provider]) return PROVIDER_NAME[provider];
  if (url.includes('mapillary.com')) return 'Mapillary';
  if (url.includes('panoramax')) return 'Panoramax';
  if (url.includes('kartaview.org')) return 'KartaView';
  if (url.includes('google.com/maps')) return 'Google Street View';
  if (url.includes('wikimedia.org')) return 'Wikimedia Commons';
  if (url.includes('openstreetmap.org')) return 'OpenStreetMap';
  return 'Source';
}

const LICENCE_URL: Record<string, string> = {
  'CC BY-SA 4.0': 'https://creativecommons.org/licenses/by-sa/4.0/',
  'CC BY-SA 3.0': 'https://creativecommons.org/licenses/by-sa/3.0/',
  'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/',
  'GFDL 1.2': 'https://www.gnu.org/licenses/old-licenses/fdl-1.2.html',
};

/** The photo's own licence, linked when it is one we know. Mapillary photos are CC BY-SA 4.0. */
function licence(value: string | undefined) {
  const name = (value || 'CC BY-SA 4.0').replace('CC-BY', 'CC BY');
  const url = LICENCE_URL[name];
  if (!url) return name;
  return (
    <a href={url} target="_blank" rel="noreferrer">
      {name}
      <span className="visually-hidden"> (opens in a new tab)</span>
    </a>
  );
}

const Key = ({ k, show }: { k: string; show?: boolean }) => (show ? <kbd aria-hidden="true">{k}</kbd> : null);

export function DetailPanel({ poi, mock, showKeys, direction, onRate, onNotVisible, onUndo, onClose, children }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const judged = Math.max(0, poi.candidates.findIndex((c) => c.image_id === poi.ai?.image_id));
  const [photoIndex, setPhotoIndex] = useState(judged);

  useEffect(() => {
    setPhotoIndex(judged);
    heading.current?.focus();
    // Only when another place is opened, not when this one is reviewed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [poi.poi_id]);

  const { ai, review, candidates } = poi;
  const type = profileTypeOf(poi);
  const photo = candidates[Math.min(photoIndex, candidates.length - 1)];
  const state = pinState(poi);
  const aiRating = confirmableRating(poi);
  const reviewed = review.status !== 'unreviewed';
  const taken = date(photo?.captured_at ?? null);

  return (
    <article className="detail" aria-labelledby="detail-name">
      {children}
      <div key={poi.poi_id} className="detail-body" data-direction={direction}>
      <div className="detail-head">
        <div>
          <h2 id="detail-name" ref={heading} tabIndex={-1}>
            {poi.name}
          </h2>
          <p className="muted">
            {poi.category.replaceAll('_', ' ')}
            {/* Uploaded places have no page to link to. */}
            {poi.osm_url && (
              <>
                {' · '}
                <a href={poi.osm_url} target="_blank" rel="noreferrer">
                  {source(poi.osm_url)}
                  <span className="visually-hidden"> (opens in a new tab)</span>
                </a>
              </>
            )}
          </p>
        </div>
        <button type="button" className="btn" onClick={onClose}>
          Close
        </button>
      </div>

      <p className="status-line">
        <Pin state={state} size={24} label subject={type.subject} />
      </p>
      {reviewed && (
        <p className="reviewed-note">
          {review.status === 'entrance_not_visible'
            ? `A human marked the ${type.subject} as not visible`
            : STATUS_TEXT[review.status as keyof typeof STATUS_TEXT]}
          {review.reviewed_at ? ` on ${date(review.reviewed_at)}` : ''}.{' '}
          <button type="button" className="btn btn--small" onClick={onUndo}>
            Undo review <Key k="U" show={showKeys} />
          </button>
        </p>
      )}

      {needsDoorPhoto(poi) && (
        <p className="door-note">
          <strong>Needs a photo taken at the door.</strong>{' '}
          {photo
            ? `This street photo does not show the ${type.subject} well enough to count steps.`
            : `There is no usable street photo of this ${type.subject}.`}
        </p>
      )}
      {photo ? (
        <figure className="photo">
          {photo.image_url ? (
            <PhotoViewer src={photo.image_url} alt={`Street-level photo near ${poi.name}`} />
          ) : (
            <p className="photo-missing">This photo was not downloaded.</p>
          )}
          <figcaption>
            {candidates.length > 1 && (
              <span className="photo-nav">
                <button
                  type="button"
                  className="btn btn--small"
                  onClick={() => setPhotoIndex((photoIndex + candidates.length - 1) % candidates.length)}
                >
                  Previous photo
                </button>
                <span>
                  Photo {photoIndex + 1} of {candidates.length}
                  {ai?.image_id === photo.image_id ? ' (judged by the AI)' : ''}
                </span>
                <button
                  type="button"
                  className="btn btn--small"
                  onClick={() => setPhotoIndex((photoIndex + 1) % candidates.length)}
                >
                  Next photo
                </button>
              </span>
            )}
            {photo.provider === 'upload' ? (
              <span>
                {taken ? `Taken ${taken}` : 'Date unknown'} · uploaded by
                {photo.creator_username ? ` ${photo.creator_username}` : ' your organisation'}
              </span>
            ) : (
              <>
                <span>
                  {taken ? `Taken ${taken}` : 'Date unknown'} · {photo.distance_meters.toFixed(0)} m from the {type.subject}
                </span>
                <span>
                  Photo: {photo.creator_username ?? 'unknown contributor'},{' '}
                  {mock || !photo.mapillary_url ? (
                    source(photo.mapillary_url, photo.provider)
                  ) : (
                    <a href={photo.mapillary_url} target="_blank" rel="noreferrer">
                      {source(photo.mapillary_url, photo.provider)}
                      <span className="visually-hidden"> (opens in a new tab)</span>
                    </a>
                  )}
                  , {licence(photo.license)}
                </span>
              </>
            )}
          </figcaption>
        </figure>
      ) : (
        <p className="photo-missing">{type.noPhotoText}</p>
      )}

      <section aria-labelledby="ai-heading">
        <h3 id="ai-heading">AI suggestion</h3>
        {type.placeholder && <p className="muted small">Placeholder checklist: these fields will be replaced.</p>}
        {ai ? (
          <>
            <dl className="facts">
              <dt>Rating</dt>
              <dd>
                <Pin state={{ kind: ai.rating, verified: false }} />
                {KIND_LABEL[ai.rating]}
              </dd>
              <ProfileFacts poi={poi} />
              <dt>Confidence</dt>
              <dd>
                {ai.confidence === null ? (
                  'Not given'
                ) : (
                  <>
                    {Math.round(ai.confidence * 100)}%{' '}
                    <meter min={0} max={1} value={ai.confidence} aria-hidden="true" />
                  </>
                )}
              </dd>
              <dt>Model</dt>
              <dd>{ai.model}</dd>
            </dl>
            {ai.reasoning && (
              <blockquote className="reasoning">
                <span className="visually-hidden">The model's reasoning: </span>
                {ai.reasoning}
              </blockquote>
            )}
          </>
        ) : (
          <p className="muted">
            {poi.candidates.length > 0
              ? 'The AI has not looked at this photo yet.'
              : `No street photo of this place was found, so there is nothing for the AI to look at. It needs a photo of the ${type.subject}.`}
          </p>
        )}
        {poi.ground_truth_wheelchair && (
          <p className="truth">
            {poi.candidates.some((c) => c.provider === 'upload') ? (
              <>
                Rating given with the upload: <strong>{KIND_LABEL[poi.ground_truth_wheelchair]}</strong>
              </>
            ) : source(poi.osm_url) === 'OpenStreetMap' ? (
              <>
                Existing OSM tag: <strong>wheelchair={poi.ground_truth_wheelchair}</strong> (evaluation place)
              </>
            ) : (
              <>
                Reference rating by a reviewer: <strong>{KIND_LABEL[poi.ground_truth_wheelchair]}</strong>
              </>
            )}
            {ai && ai.rating !== 'unclear' && ai.rating !== poi.ground_truth_wheelchair && '. The AI disagrees.'}
          </p>
        )}
      </section>

      {isReviewable(poi) && (
        <p className="muted small">
          {FEATURES.osmBridge
            ? 'Reviews stay in this browser. Nothing goes to OpenStreetMap unless you choose "Send to OpenStreetMap".'
            : 'Reviews stay in this browser. Nothing is sent to OpenStreetMap or Wheelmap.'}
        </p>
      )}
      {isReviewable(poi) && (
        <section aria-labelledby="review-heading" className="actions">
          <h3 id="review-heading">Your review</h3>
          {aiRating && (
            <button type="button" className="btn btn--primary btn--wide" onClick={() => onRate(aiRating)}>
              Confirm: {KIND_LABEL[aiRating]} <Key k="C" show={showKeys} />
            </button>
          )}
          <fieldset className="segmented">
            <legend>{aiRating ? 'Or correct it to' : 'Rate it yourself'}</legend>
            {RATINGS.map((rating, i) => (
              <button
                key={rating}
                type="button"
                className={`btn btn--rate btn--rate-${rating}`}
                aria-pressed={review.rating === rating}
                onClick={() => onRate(rating)}
              >
                <Pin state={{ kind: rating, verified: true }} size={18} />
                {KIND_LABEL[rating]} <Key k={String(i + 1)} show={showKeys} />
              </button>
            ))}
          </fieldset>
          <button
            type="button"
            className="btn btn--wide"
            aria-pressed={review.status === 'entrance_not_visible'}
            onClick={onNotVisible}
          >
            {type.notVisibleLabel} <Key k="X" show={showKeys} />
          </button>
        </section>
      )}
      </div>
    </article>
  );
}
