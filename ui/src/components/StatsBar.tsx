import type { LoadedPoi } from '../data/source';

export function StatsBar({ pois }: { pois: LoadedPoi[] }) {
  const aiRated = pois.filter((p) => p.ai && p.ai.rating !== 'unclear').length;
  const verified = pois.filter((p) => p.review.status === 'confirmed' || p.review.status === 'corrected');
  // Agreement only counts places where the AI gave a rating a human could agree or disagree with.
  const comparable = verified.filter((p) => p.ai && p.ai.rating !== 'unclear');
  const agreed = comparable.filter((p) => p.review.status === 'confirmed').length;
  const agreement = comparable.length
    ? `${agreed} of ${comparable.length} (${Math.round((100 * agreed) / comparable.length)}%)`
    : 'no reviews yet';

  return (
    <dl className="stats" aria-label="Statistics">
      <div>
        <dt>Places</dt>
        <dd>{pois.length}</dd>
      </div>
      <div>
        <dt>AI-rated</dt>
        <dd>{aiRated}</dd>
      </div>
      <div>
        <dt>Human-verified</dt>
        <dd>{verified.length}</dd>
      </div>
      <div>
        <dt>Humans agreed with AI</dt>
        <dd>{agreement}</dd>
      </div>
    </dl>
  );
}
