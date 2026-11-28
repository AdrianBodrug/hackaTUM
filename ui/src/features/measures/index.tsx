import { useEffect, useMemo, useRef, useState } from 'react';
import { FEATURES } from '../../config/features';
import { Pin } from '../../components/Pin';
import { pinState } from '../../rating';
import type { Extension, ExtensionPanelProps } from '../registry';
import { BUDGET, COSTS_ARE_PLACEHOLDER } from './config';
import {
  MEASURE_LABEL,
  categoryLabel,
  euros,
  explanation,
  plan,
  rangeText,
  resultSentence,
  type Candidate,
  type RankedCandidate,
} from './logic';
import './measures.css';

function Measures({ candidate }: { candidate: Candidate }) {
  const steps = `${candidate.steps}${candidate.estimated ? '+' : ''} ${candidate.steps === 1 ? 'step' : 'steps'}`;
  return (
    <ul className="measures__measures small">
      <li>
        {MEASURE_LABEL[candidate.measure]} ({steps}
        {candidate.estimated ? ', estimated' : ''})
      </li>
      {candidate.addOns.map((a) => (
        <li key={a.label}>
          {a.label}
          {a.details ? `: ${a.details.map((d) => d.replace(/_/g, ' ')).join(', ')}` : ''}
        </li>
      ))}
    </ul>
  );
}

function PlaceHeader({ candidate, onSelect }: { candidate: Candidate; onSelect: (id: string) => void }) {
  const { poi } = candidate;
  return (
    <div className="measures__head">
      <Pin state={pinState(poi)} />
      <button type="button" className="measures__name" onClick={() => onSelect(poi.poi_id)}>
        {poi.name}
      </button>
      <span className="muted small">{categoryLabel(poi.category)}</span>
    </div>
  );
}

function Draft({ candidate }: { candidate: Candidate }) {
  if (candidate.poi.review.status !== 'unreviewed') return null;
  return <p className="measures__draft small">Draft: AI suggestion, not confirmed</p>;
}

function Entry({ c, onSelect }: { c: RankedCandidate; onSelect: (id: string) => void }) {
  return (
    <li className={`measures__entry${c.selected ? ' measures__entry--in' : ''}`}>
      <span className="measures__rank">
        <span className="visually-hidden">Rank </span>
        {c.rank}
      </span>
      <div className="measures__body">
        <PlaceHeader candidate={c} onSelect={onSelect} />
        <p className={`measures__status small${c.selected ? ' measures__status--in' : ''}`}>
          <span aria-hidden="true">{c.selected ? '✓ ' : '– '}</span>
          {c.selected ? 'In budget' : 'Over budget'}
        </p>
        <Measures candidate={c} />
        <p className="small">Cost: {rangeText(c.cost)}</p>
        <p className="small muted">{explanation(c)}</p>
        <Draft candidate={c} />
      </div>
    </li>
  );
}

function MeasuresPanel({ pois, onSelect, onHighlight }: ExtensionPanelProps) {
  const [budget, setBudget] = useState(BUDGET.default);
  const result = useMemo(() => plan(pois, budget), [pois, budget]);

  // Keep the latest callback without re-running the effect when its identity changes.
  const highlightRef = useRef(onHighlight);
  highlightRef.current = onHighlight;
  const selectedKey = result.selectedIds.join('|');
  useEffect(() => {
    highlightRef.current(selectedKey ? selectedKey.split('|') : []);
  }, [selectedKey]);
  useEffect(() => () => highlightRef.current(null), []);

  return (
    <section className="measures" aria-labelledby="measures-title">
      <h2 id="measures-title">Improvement measures</h2>
      <p className="small muted">
        Places that are limited or not accessible because of steps, ranked by benefit per euro.
      </p>

      <div className="measures__budget">
        <label htmlFor="measures-budget">Budget</label>
        <output htmlFor="measures-budget" className="measures__value">
          {euros(budget)}
        </output>
        <input
          id="measures-budget"
          type="range"
          min={BUDGET.min}
          max={BUDGET.max}
          step={BUDGET.step}
          value={budget}
          aria-valuetext={euros(budget)}
          onChange={(e) => setBudget(Number(e.target.value))}
        />
      </div>

      <div aria-live="polite">
        <p className="measures__sentence">{resultSentence(budget, result)}</p>
      </div>
      <p className="small muted">
        Accessible now = verified as accessible by a human, or already tagged wheelchair=yes in OpenStreetMap
        ({result.accessibleNow} of {result.total} places).{' '}
        {COSTS_ARE_PLACEHOLDER && <strong>All cost ranges are placeholders, not real prices.</strong>}
      </p>

      <h3>Ranked places ({result.ranked.length})</h3>
      {result.ranked.length === 0 ? (
        <p className="muted small">No place with steps to fix.</p>
      ) : (
        <ol className="measures__list">
          {result.ranked.map((c) => (
            <Entry key={c.poi.poi_id} c={c} onSelect={onSelect} />
          ))}
        </ol>
      )}

      {result.caseByCase.length > 0 && (
        <>
          <h3>Case by case ({result.caseByCase.length})</h3>
          <p className="small muted">4 or more steps. No cost range; never selected by the budget.</p>
          <ul className="measures__list">
            {result.caseByCase.map((c) => (
              <li key={c.poi.poi_id} className="measures__entry">
                <div className="measures__body">
                  <PlaceHeader candidate={c} onSelect={onSelect} />
                  <Measures candidate={c} />
                  <Draft candidate={c} />
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export const measuresExtension: Extension = {
  id: 'measures',
  label: 'Measures',
  enabled: FEATURES.measures,
  Panel: MeasuresPanel,
};
