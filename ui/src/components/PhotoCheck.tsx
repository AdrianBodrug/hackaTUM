import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { findJudgeService, judgePhoto, type JudgeResult, type JudgeService } from '../data/judge';
import type { LoadedPoi } from '../data/source';
import { KIND_LABEL } from '../rating';
import { UNREVIEWED } from '../review';
import { Pin } from './Pin';
import { ProfileFacts } from './ProfileFacts';

interface Props {
  /** The place the photo belongs to. Both are optional: without them the AI just judges the door. */
  placeName?: string;
  category?: string;
  /** Shown instead when no photo check service is running on this computer. */
  fallback?: ReactNode;
}

type State =
  | { step: 'idle' }
  | { step: 'working' }
  | { step: 'done'; result: JudgeResult }
  | { step: 'error'; message: string };

/**
 * Upload one photo taken in front of a door and show the AI's draft for it. The answer is a draft
 * like every other AI suggestion: nothing is saved and nothing counts until a human confirms it.
 */
export function PhotoCheck({ placeName = '', category = '', fallback }: Props) {
  const [service, setService] = useState<JudgeService | null | undefined>(undefined);
  const [state, setState] = useState<State>({ step: 'idle' });
  const [preview, setPreview] = useState<string | null>(null);
  const inputId = useId();
  const latest = useRef(0);

  useEffect(() => {
    let alive = true;
    void findJudgeService().then((found) => alive && setService(found));
    return () => {
      alive = false;
    };
  }, []);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  if (service === undefined) return <p className="muted small">Looking for the photo check…</p>;
  if (service === null) {
    return (
      <>
        {fallback ?? (
          <p className="muted small">
            The photo check is not running on this computer. Start it with{' '}
            <code>python vision/judge_server.py</code>.
          </p>
        )}
      </>
    );
  }

  const check = async (photo: File | undefined) => {
    if (!photo) return;
    const run = ++latest.current;
    setPreview(URL.createObjectURL(photo));
    setState({ step: 'working' });
    try {
      const result = await judgePhoto(photo, placeName, category);
      if (run === latest.current) setState({ step: 'done', result });
    } catch (e) {
      if (run === latest.current) setState({ step: 'error', message: e instanceof Error ? e.message : String(e) });
    }
  };

  // The same fact rows as in the detail panel, fed with the uploaded photo's answer.
  const asPlace = (result: JudgeResult): LoadedPoi => ({
    poi_id: 'upload',
    osm_url: '',
    name: placeName || 'Your photo',
    category: category || 'place',
    lat: 0,
    lon: 0,
    ground_truth_wheelchair: null,
    candidates: [],
    ai: result.ai,
    review: UNREVIEWED,
  });

  return (
    <div className="photo-check">
      <label htmlFor={inputId} className="btn btn--primary btn--small photo-check__pick">
        {state.step === 'idle' ? 'Choose or take a photo' : 'Check another photo'}
      </label>
      <input
        id={inputId}
        className="visually-hidden"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        onChange={(e) => {
          void check(e.target.files?.[0]);
          e.target.value = '';
        }}
      />
      <p className="muted small">
        {service.backend === 'anthropic'
          ? 'The photo is sent to the AI service (Claude) for this one answer. It is not stored.'
          : 'The photo is checked by the AI on this computer. It is not stored.'}
      </p>
      {preview && <img className="photo-check__preview" src={preview} alt="The photo you chose" />}
      <div aria-live="polite">
        {state.step === 'working' && <p className="photo-check__status">The AI is looking at the photo…</p>}
        {state.step === 'error' && (
          <p className="photo-check__status photo-check__status--error" role="alert">
            {state.message}
          </p>
        )}
        {state.step === 'done' && (
          <div className="photo-check__result">
            <p className="status-line">
              <Pin state={{ kind: state.result.ai.rating, verified: false }} size={22} label />
            </p>
            {state.result.feedback && <p className="photo-check__feedback">{state.result.feedback}</p>}
            <dl className="facts">
              <dt>Rating</dt>
              <dd>{KIND_LABEL[state.result.ai.rating]}</dd>
              <ProfileFacts poi={asPlace(state.result)} />
              <dt>Confidence</dt>
              <dd>
                {state.result.ai.confidence === null ? 'Not given' : `${Math.round(state.result.ai.confidence * 100)}%`}
              </dd>
            </dl>
            {state.result.ai.reasoning && <blockquote className="reasoning">{state.result.ai.reasoning}</blockquote>}
            <p className="muted small">
              AI draft by {state.result.ai.model}, {state.result.seconds.toFixed(1)} s. A human confirms it before it
              counts.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
