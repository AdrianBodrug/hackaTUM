import { useEffect, useState } from 'react';

interface Props {
  left: number;
  total: number;
  done: number;
  startedAt: number;
  finished: boolean;
  onSkip: () => void;
  onBack: () => void;
  onExit: () => void;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

function elapsedText(startedAt: number): string {
  const minutes = (Date.now() - startedAt) / 60000;
  return minutes < 1 ? 'under 1 minute' : plural(Math.round(minutes), 'minute');
}

export function ReviewBar({ left, total, done, startedAt, finished, onSkip, onBack, onExit }: Props) {
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick((n) => n + 1), 5000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <section className="review-bar" aria-label="Review mode">
      <p className="review-counter">
        {/* Keyed by the number, so each finished review gives a small visual confirmation. */}
        <span key={done} className="review-count">
          {done}
        </span>{' '}
        {done === 1 ? 'place' : 'places'} reviewed in {elapsedText(startedAt)}
      </p>
      <progress className="review-progress" max={Math.max(1, total)} value={total - left} aria-label="Review progress" />
      <div className="review-nav">
        <p>{finished ? 'Nothing left to review. Well done.' : `${left} left, least certain first`}</p>
        {!finished && (
          <>
            <button type="button" className="btn btn--small" onClick={onBack}>
              Back <kbd aria-hidden="true">P</kbd>
            </button>
            <button type="button" className="btn btn--small" onClick={onSkip}>
              Skip <kbd aria-hidden="true">N</kbd>
            </button>
          </>
        )}
        <button type="button" className="btn btn--small" onClick={onExit}>
          Exit review <kbd aria-hidden="true">Esc</kbd>
        </button>
      </div>
    </section>
  );
}
