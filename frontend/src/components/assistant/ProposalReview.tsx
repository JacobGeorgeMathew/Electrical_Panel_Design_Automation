import {useEffect, useState} from 'react';
import type {AssistantOperation, AssistantProposalReview} from '../../types/assistant';
import type {ResolvedDocument} from '../../types/document';

const operationLabels: Record<AssistantOperation['type'], string> = {
  UpdateRequirement: 'Update requirement', MoveComponent: 'Move component', SetPlacementLock: 'Set placement lock',
  ChangeComponentRating: 'Change component rating', ResizeEnclosure: 'Resize enclosure',
  OptimizePlacement: 'Optimize placement', MoveSymbol: 'Move schematic symbol', UpdateSchematicLabel: 'Update schematic label',
};
const checkLabels = {
  requirement_rules: 'Requirement rules', physical_constraints: 'Physical constraints',
  routing: 'Routing', physical_validation: 'Physical validation',
};
const heading = (value: string) => value.replace(/_/g, ' ');
const point = ({x, y, z}: {x: number; y: number; z?: number}) => `${x}, ${y}${z === undefined ? '' : `, ${z}`} mm`;
const numberWithUnit = (value: number, unit: string) => `${value} ${unit}`;
const valueText = (value: unknown, unit?: string | null) => value == null ? 'Unset'
  : typeof value === 'number' && unit ? numberWithUnit(value, unit)
  : typeof value === 'string' ? value || 'Empty' : JSON.stringify(value);

function comparedValues({snapshots}: ResolvedDocument, operation: AssistantOperation): Record<string, string> {
  const {requirements, cem, pdm, schematic} = snapshots;
  switch (operation.type) {
    case 'UpdateRequirement': {
      const item = requirements.items.find(value => value.id === operation.target.requirement_id);
      return {'Requirement value': valueText(item?.value, item?.unit), 'Requirement state': valueText(item?.state),
        'Value source': valueText(item?.source), 'Requirement message': valueText(item?.message),
        'Requirements validation': requirements.is_valid ? 'Valid' : 'Unresolved or invalid'};
    }
    case 'MoveComponent': {
      const component = pdm?.components.find(value => value.id === operation.target.pdm_component_id);
      if (!component) return {};
      return {'Component position': point(component.position), ...Object.fromEntries(component.terminals.map(({id, x, y, z}) => [
        `Terminal ${id}`, typeof x === 'number' && typeof y === 'number' && typeof z === 'number'
          ? point({x, y, z}) : 'Coordinates unavailable',
      ]))};
    }
    case 'SetPlacementLock': {
      const component = pdm?.components.find(value => value.id === operation.target.pdm_component_id);
      return component ? {'Placement lock': component.placement_locked ? 'Locked' : 'Unlocked'} : {};
    }
    case 'ChangeComponentRating': {
      const component = cem?.components.find(value => value.id === operation.target.cem_component_id);
      return component ? {'Current rating': numberWithUnit(component.current_rating, 'A'),
        'Catalog item': component.catalog_id, 'Catalog version': valueText(component.component_version_id)} : {};
    }
    case 'ResizeEnclosure':
      return pdm ? {'Enclosure': pdm.enclosure_id,
        'Dimensions (width × height × depth)': `${pdm.enclosure_width} × ${pdm.enclosure_height} × ${pdm.enclosure_depth} mm`,
        'Mounting plate offset': point({x: pdm.mounting_plate_x, y: pdm.mounting_plate_y, z: pdm.mounting_plate_z}),
        'IP rating': pdm.ip_rating} : {};
    case 'OptimizePlacement':
      return Object.fromEntries((pdm?.components ?? []).map(component => [
        `${component.cem_component_id} · ${component.id}`, point(component.position),
      ]));
    case 'MoveSymbol': {
      const symbol = schematic?.symbols.find(value => value.id === operation.target.symbol_id);
      if (!symbol) return {};
      const pins = new Set(symbol.pins.map(pin => pin.id));
      return {'Symbol position': point(symbol.position),
        ...Object.fromEntries(symbol.pins.map(pin => [`Pin ${pin.id}`, point(pin.position)])),
        ...Object.fromEntries(schematic!.wires.flatMap(wire => [
          ...(pins.has(wire.source_pin_id) && wire.waypoints.length ? [[`Wire ${wire.id} source`, point(wire.waypoints[0])]] : []),
          ...(pins.has(wire.target_pin_id) && wire.waypoints.length ? [[`Wire ${wire.id} target`, point(wire.waypoints[wire.waypoints.length - 1])]] : []),
        ]))};
    }
    case 'UpdateSchematicLabel': {
      if (!schematic) return {};
      const items = {symbol: schematic.symbols, wire: schematic.wires, pin: schematic.symbols.flatMap(symbol => symbol.pins)};
      return {'Schematic label': valueText(items[operation.target.kind].find(value => value.id === operation.target.id)?.label)};
    }
  }
}

interface Props {
  review: AssistantProposalReview;
  before: ResolvedDocument | null;
  input?: string;
  stale: boolean;
  applyBlocked: string | null;
  pending: boolean;
  retryApply: boolean;
  onApply: () => void;
  onReject: () => void;
}

export function ProposalReview({review, before, input, stale, applyBlocked, pending, retryApply, onApply, onReject}: Props) {
  const {record: {proposal, preview, evidence, expires_at, versions}, decision} = review;
  const [now, setNow] = useState(Date.now);
  const expiration = Date.parse(expires_at);
  useEffect(() => {
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(0, expiration - Date.now()));
    return () => window.clearTimeout(timer);
  }, [expiration]);
  const expired = now >= expiration;
  const status = stale ? 'The working document has changed. Open the current draft and create a new preview.'
    : expired && !retryApply ? 'This proposal expired. Create a new preview.' : applyBlocked;
  const operation = proposal.batch.operations[0];
  const from = before ? comparedValues(before, operation) : {};
  const to = comparedValues(preview.candidate, operation);
  const fields = [...new Set([...Object.keys(from), ...Object.keys(to)])].filter(field => from[field] !== to[field]);

  return <article className="assistant-review" aria-label="Proposal review">
    <header>
      <h3>{operationLabels[operation.type]}</h3>
      <p>Proposal <code>{proposal.proposal_id}</code></p>
      {decision ? <p role="status">{decision.status === 'APPLIED' ? 'Applied to the working draft.' : 'Proposal rejected.'}</p>
        : <>
          <p>Review expires <time dateTime={expires_at}>{new Date(expires_at).toLocaleTimeString()}</time>.</p>
          {status && <p role="status">{status}</p>}
        </>}
    </header>
    <section aria-label="Affected objects and proposed changes">
      <h4>Affected objects and proposed changes</h4>
      <p>{Object.entries(operation.target).map(([field, id]) => <span key={field}>{heading(field)} <code>{id}</code>{' '}</span>)}</p>
      {fields.length > 0 && <table>
        <thead><tr><th scope="col">Field</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>
        <tbody>{fields.map(field => <tr key={field}>
          <th scope="row">{field}</th><td>{from[field] ?? (before ? 'Unset' : 'Reviewed base unavailable')}</td>
          <td>{to[field] ?? 'Unset'}</td>
        </tr>)}</tbody>
      </table>}
      {preview.changes.length > 0 ? <ul>{preview.changes.map(change => <li key={`${change.operation_id}:${change.model}`}>
        <code>{change.target_id}</code> · {change.model.toUpperCase()} · {change.changed_fields.map(heading).join(', ')}
      </li>)}</ul> : <p>The preview reports no snapshot changes.</p>}
      {proposal.rationale.object_ids.length > 0 && <p>Referenced objects {proposal.rationale.object_ids.map(id => <code key={id}>{id}{' '}</code>)}</p>}
    </section>
    <section aria-label="Validation consequences">
      <h4>Validation consequences</h4>
      {preview.required_checks.length > 0 ? <ul>{preview.required_checks.map(check => <li key={check.code}>
        {checkLabels[check.code]} · {check.status}
      </li>)}</ul> : <p>No additional checks required by this preview.</p>}
      {preview.dirty_stages.length > 0 && <p>Stages requiring recompute · {preview.dirty_stages.map(heading).join(', ')}</p>}
      {Object.values(preview.objective_explanations ?? {}).map(explanation => <p key={explanation}>{explanation}</p>)}
    </section>
    <section aria-label="Cited explanation">
      <h4>Cited explanation</h4>
      <p>{heading(proposal.rationale.kind)} · {proposal.rationale.text}</p>
      {evidence.length > 0 && <ol>{evidence.map(({citation, source_id, source_version, source_sha256}, index) => <li key={index}>
        {source_id === 'user-input' ? 'Submitted requirement text' : source_id} · characters {citation.start + 1}–{citation.end}
        {source_id === 'user-input' && input && <q>{Array.from(input).slice(citation.start, citation.end).join('').trim()}</q>}
        <details><summary>Source reference</summary><p>Version <code>{source_version}</code></p><p>SHA-256 <code>{source_sha256}</code></p></details>
      </li>)}</ol>}
      <details><summary>Model and prompt versions</summary><p>Model <code>{versions.model}</code> · Prompt <code>{versions.prompt}</code></p></details>
    </section>
    {!decision && <div className="assistant-actions">
      <button type="button" className="editor-tool" disabled={pending || !!status || (expired && !retryApply)} onClick={onApply}>
        {retryApply ? 'Retry Apply' : 'Apply proposal'}
      </button>
      <button type="button" className="editor-tool" disabled={pending} onClick={onReject}>Reject proposal</button>
    </div>}
  </article>;
}
