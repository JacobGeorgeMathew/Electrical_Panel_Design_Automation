import {useProjectStore} from '../../stores/projectStore';
import type {PhysicalDesignModel} from '../../types/pdm';

/** Bounded PDM ownership only; no arbitrary CAD feature editing or inferred IDs. */
export function AssemblyHierarchy({model}: {model?: PhysicalDesignModel | null}) {
  const {pdm, selectedObjectId, selectObject} = useProjectStore();
  const source = model === undefined ? pdm : model;
  if (!source) return <p>No saved assembly hierarchy.</p>;
  const components = source.components || [], rails = source.rails || [];
  const hardware = [...(source.ducts || []).map(p => ({id:p.id, name:p.label})),
    ...(source.accessories || []).map(p => ({id:p.id, name:p.name}))];
  if (components.length + rails.length + hardware.length + (source.routes?.length || 0) > 10000)
    return <p role="alert">Assembly exceeds the supported 10,000 object limit.</p>;
  const node = (id: string, name: string, engineeringId = id) => {
    const exists = pdm && (pdm.components.some(p => p.id === id && p.cem_component_id === engineeringId) ||
      [...(pdm.rails || []), ...(pdm.ducts || []), ...(pdm.accessories || []), ...(pdm.routes || [])].some(p => p.id === id));
    return <button className="browser-item" aria-label={`Select assembly ${id}`} aria-pressed={selectedObjectId === engineeringId}
      title={exists ? id : 'Object is absent from the displayed PDM.'} disabled={!exists}
      onClick={() => selectObject(id)}>{name} <small>{id}</small></button>;
  };
  const devices = (railId?: string) => components.filter(p => railId ? p.rail_id === railId : !rails.some(r => r.id === p.rail_id))
    .map(p => <li key={p.id}>{node(p.id, p.name, p.cem_component_id)}</li>);
  return <div aria-label="Assembly hierarchy" className="assembly-hierarchy">
    <details open><summary>Assembly · {source.id}</summary><ul>
      {rails.map(rail => <li key={rail.id}>{node(rail.id, rail.label)}<ul>{devices(rail.id)}</ul></li>)}
      {devices()}
      {hardware.length > 0 && <li><details><summary>Cabinet, ducts & accessories</summary><ul>{hardware.map(p => <li key={p.id}>{node(p.id, p.name)}</li>)}</ul></details></li>}
      {!!source.routes?.length && <li><details><summary>Wire routes</summary><ul>{source.routes.map(p => <li key={p.id}>{node(p.id, p.net_name, p.conductor_id || p.id)}</li>)}</ul></details></li>}
    </ul></details>
  </div>;
}
