import type {EvidenceState, LoadSchedule, TracedInput} from '../../types/loads';
import {newFeeder, newLoad, newLoadSchedule} from '../../types/loads';

interface Props { value?: LoadSchedule; disabled: boolean; onChange: (value: LoadSchedule) => void; }

const isTrace = (item: any) => item && typeof item === 'object' && 'value' in item && Array.isArray(item.evidence_ids);

export function LoadScheduleEditor({value, disabled, onChange}: Props) {
  if (!value) return <section aria-label="Per-feeder loads">
    <p>Legacy DB defaults are prototype assumptions. Actual connected loads, diversity applicability and environment are unspecified.</p>
    <button type="button" disabled={disabled} onClick={()=>onChange(newLoadSchedule())}>Start per-feeder load schedule</button>
  </section>;
  // Preserve unsupported imported values for explicit review rather than replacing them.
  if (value.schema_version !== '1.0.0' || !Array.isArray(value.feeders) || !value.environment || !Array.isArray(value.evidence) ||
    !['ambient_temperature','altitude','installation_method'].every(k=>isTrace(value.environment[k as keyof typeof value.environment])) ||
    !value.feeders.every(f=>f && isTrace(f.phase_assignment) && Array.isArray(f.loads) &&
      f.loads.every(l=>l && isTrace(l.connected_current) && isTrace(l.demand_factor) && isTrace(l.power_factor)))) {
    return <p role="alert">This load schedule cannot be edited here. Retain the saved data and review its contract.</p>;
  }
  const change = (edit: (copy: LoadSchedule) => void) => { const copy = structuredClone(value); edit(copy); onChange(copy); };
  const trace = (label: string, path: string, item: TracedInput<any>, update: (copy: LoadSchedule, next: any)=>void,
    unit?: string, options?: string[]) => {
    const sourceId = `source:${path}`;
    const source = value.evidence.find(e=>e.id===item.evidence_ids[0]);
    const set = (raw: string, state: EvidenceState = item.state) => change(copy=>{
      const nextValue = raw === '' ? null : unit ? Number(raw) : raw;
      if (typeof nextValue === 'number' && !Number.isFinite(nextValue)) return;
      const evidenceId = item.evidence_ids[0] || sourceId;
      if (nextValue !== null && !copy.evidence.some(e=>e.id===evidenceId)) copy.evidence.push({id: evidenceId,
        kind: 'USER', reference: 'Questionnaire user entry; independent verification pending', locator: null});
      update(copy, {...item, value: nextValue, state: nextValue === null ? 'MISSING' : state === 'MISSING' ? 'CONFIRMED' : state,
        evidence_ids: nextValue === null ? item.evidence_ids : item.evidence_ids.length ? item.evidence_ids : [evidenceId]});
    });
    return <div key={path} className="my-2 flex flex-wrap gap-2">
      <label>{label}{unit ? ` (${unit})` : ''} {options ? <select aria-label={label} disabled={disabled} value={item.value??''} onChange={e=>set(e.target.value)}>
        <option value="">Missing</option>{options.map(o=><option key={o}>{o}</option>)}
      </select> : <input aria-label={label} disabled={disabled} type={unit?'number':'text'} step="any" value={item.value??''} onChange={e=>set(e.target.value)}/>}</label>
      <select aria-label={`${label} state`} disabled={disabled||item.value===null} value={item.state}
        onChange={e=>set(String(item.value??''),e.target.value as EvidenceState)}>
        {['MISSING','CONFIRMED','ASSUMED','DERIVED'].map(s=><option key={s}>{s}</option>)}
      </select>
      {source && <label>Source evidence <input aria-label={`${label} source`} disabled={disabled} value={source.reference}
        onChange={e=>change(copy=>{copy.evidence.find(row=>row.id===source.id)!.reference=e.target.value;})}/></label>}
    </div>;
  };
  return <section aria-label="Per-feeder loads" className="load-schedule rounded-xl border border-slate-700 p-4 text-sm">
    <h3>Per-feeder loads and traceability</h3>
    <p>Enter RMS current per line. Leave unknown data blank; incomplete schedules can be saved as drafts. Load-aware calculation and selection await reviewed methods. This schedule blocks generation through the legacy feeder pattern.</p>
    {trace('Ambient temperature','ambient',value.environment.ambient_temperature,(c,n)=>{c.environment.ambient_temperature=n;},'degC')}
    {trace('Altitude','altitude',value.environment.altitude,(c,n)=>{c.environment.altitude=n;},'m')}
    {trace('Installation method','installation',value.environment.installation_method,(c,n)=>{c.environment.installation_method=n;})}
    {value.feeders.map((feeder,fi)=><fieldset key={feeder.id} className="my-3 border border-slate-700 p-3">
      <legend>{feeder.name} · {feeder.id}</legend>
      <label>Feeder name <input aria-label={`Feeder ${fi+1} name`} disabled={disabled} value={feeder.name} onChange={e=>change(c=>{c.feeders[fi].name=e.target.value;})}/></label>
      <button type="button" disabled={disabled} onClick={()=>change(c=>{c.feeders.splice(fi,1);})}>Remove feeder</button>
      {trace(`Feeder ${fi+1} phase`,feeder.id,feeder.phase_assignment,(c,n)=>{c.feeders[fi].phase_assignment=n;},undefined,['L1','L2','L3','BALANCED_3P'])}
      {feeder.loads.map((load,li)=><div key={load.id} className="my-2 border-t border-slate-700">
        <p>Load ID: {load.id}</p>
        <label>Load name <input aria-label={`Feeder ${fi+1} load ${li+1} name`} disabled={disabled} value={load.name} onChange={e=>change(c=>{c.feeders[fi].loads[li].name=e.target.value;})}/></label>
        {(['connected_current','demand_factor','power_factor'] as const).map(key=>trace(`${feeder.name} / ${load.name} ${key}`,`${load.id}:${key}`,load[key],(c,n)=>{c.feeders[fi].loads[li][key]=n;},load[key].unit))}
        <button type="button" disabled={disabled} onClick={()=>change(c=>{c.feeders[fi].loads.splice(li,1);})}>Remove load</button>
      </div>)}
      <button type="button" disabled={disabled} onClick={()=>change(c=>{c.feeders[fi].loads.push(newLoad());})}>Add load</button>
    </fieldset>)}
    <button type="button" disabled={disabled} onClick={()=>change(c=>{c.feeders.push(newFeeder());})}>Add feeder</button>
  </section>;
}
