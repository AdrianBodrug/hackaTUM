import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { LoadedPoi } from '../data/source';
import type { Rating, StepCount } from '../data/types';
import { KIND_LABEL, pinState } from '../rating';
import { confirmableRating, isReviewable } from '../review';
import { Pin } from './Pin';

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
const STEPS: Record<StepCount, string> = { '0': 'No step', '1': '1 step', '2+': '2 or more steps', unclear: 'Unclear' };
const STATUS_TEXT = {
  confirmed: 'A human confirmed the AI rating',
  corrected: 'A human set this rating',
  entrance_not_visible: 'A human marked the entrance as not visible',
} as const;

const yesNo = (value: boolean | null, unknown = 'Unclear') => (value === null ? unknown : value ? 'Yes' : 'No');
const date = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : null;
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
            {poi.category.replaceAll('_', ' ')} ·{' '}
            <a href={poi.osm_url} target="_blank" rel="noreferrer">
              OpenStreetMap<span className="visually-hidden"> (opens in a new tab)</span>
            </a>
          </p>
        </div>
        <button type="button" className="btn" onClick={onClose}>
          Close
        </button>
      </div>

      <p className="status-line">
        <Pin state={state} size={24} label />
      </p>
      {reviewed && (
        <p className="reviewed-note">
          {STATUS_TEXT[review.status as keyof typeof STATUS_TEXT]}
          {review.reviewed_at ? ` on ${date(review.reviewed_at)}` : ''}.{' '}
          <button type="button" className="btn btn--small" onClick={onUndo}>
            Undo review <Key k="U" show={showKeys} />
          </button>
        </p>
      )}

      {photo ? (
        <figure className="photo">
          {photo.image_url ? (
            <img src={photo.image_url} alt={`Street-level photo near ${poi.name}`} />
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
            <span>
              {taken ? `Taken ${taken}` : 'Date unknown'} · {photo.distance_meters.toFixed(0)} m from the place
            </span>
            <span>
              Photo: {photo.creator_username ?? 'unknown contributor'},{' '}
              {mock ? 'Mapillary' : (
                <a href={photo.mapillary_url} target="_blank" rel="noreferrer">
                  Mapillary<span className="visually-hidden"> (opens in a new tab)</span>
                </a>
              )}
              ,{' '}
              <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">
                CC BY-SA 4.0<span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            </span>
          </figcaption>
        </figure>
      ) : (
        <p className="photo-missing">No street-level photo shows this entrance. A volunteer needs to visit.</p>
      )}

      <section aria-labelledby="ai-heading">
        <h3 id="ai-heading">AI suggestion</h3>
        {ai ? (
          <>
            <dl className="facts">
              <dt>Rating</dt>
              <dd>
                <Pin state={{ kind: ai.rating, verified: false }} />
                {KIND_LABEL[ai.rating]}
              </dd>
              <dt>Steps</dt>
              <dd>{STEPS[ai.step_count] ?? ai.step_count}</dd>
              <dt>Ramp visible</dt>
              <dd>{yesNo(ai.ramp_visible)}</dd>
              <dt>Entrance visible</dt>
              <dd>{yesNo(ai.entrance_visible)}</dd>
              <dt>Sign matches name</dt>
              <dd>{yesNo(ai.name_match, 'No sign readable')}</dd>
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
          <p className="muted">The AI has not looked at this place.</p>
        )}
        {poi.ground_truth_wheelchair && (
          <p className="truth">
            Existing OSM tag: <strong>wheelchair={poi.ground_truth_wheelchair}</strong> (evaluation place)
            {ai && ai.rating !== 'unclear' && ai.rating !== poi.ground_truth_wheelchair && '. The AI disagrees.'}
          </p>
        )}
      </section>

      {isReviewable(poi) && (
        <p className="muted small">Reviews stay in this browser. Nothing is sent to OpenStreetMap or Wheelmap.</p>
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
                className="btn"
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
            Entrance not visible <Key k="X" show={showKeys} />
          </button>
        </section>
      )}
      </div>
    </article>
  );
}
