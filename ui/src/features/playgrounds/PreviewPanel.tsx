import type { ExtensionPanelProps } from '../registry';

/** Sits above the place list so nobody mistakes the sample playgrounds for real results. */
export function PreviewPanel(_props: ExtensionPanelProps) {
  return (
    <section className="pg-preview" aria-labelledby="pg-preview-heading">
      <h2 id="pg-preview-heading" className="pg-preview__title">
        Preview with invented sample data
      </h2>
      <p className="small">
        These playgrounds and the AI answers are made up to show the review flow. They are not real results. The
        checklist fields are placeholders until the published playground checklist replaces them.
      </p>
    </section>
  );
}
