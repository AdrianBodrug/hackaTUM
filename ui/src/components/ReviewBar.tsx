import { useEffect, useState } from 'react';

interface Props {
  left: number;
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

export function ReviewBar({ left, done, startedAt, finished, onSkip, onBack, onExit }: Props) {
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick((n) => n + 1), 5000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <section className="review-bar" aria-label="Review mode">
      <p className="review-counter">
        {plural(done, 'place')} reviewed in {elapsedText(startedAt)}
      </p>
      <p>{finished ? 'Nothing left to review. Well done.' : `${plural(left, 'place')} left, least certain first.`}</p>
      <div className="review-nav">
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
      {!finished && (
        <p className="muted small">
          Keys: <kbd>C</kbd> confirm, <kbd>1</kbd> accessible, <kbd>2</kbd> partly, <kbd>3</kbd> not accessible,{' '}
          <kbd>X</kbd> entrance not visible, <kbd>U</kbd> undo, <kbd>N</kbd> skip, <kbd>P</kbd> back, <kbd>Esc</kbd> exit.
        </p>
      )}
    </section>
  );
}
