import {useEffect,useState} from 'react';
import {MousePointer2,Ruler} from 'lucide-react';
import {useProjectStore} from '../../stores/projectStore';
import {useWorkspaceStore} from '../../stores/workspaceStore';
import {componentTransform} from '../threeD/editorGeometry';
import type {SchematicGraphData} from '../schematic/schematicGraph';
import {canEditEngineering,proposeOperation} from '../../stores/operationActions';
import {useCommandStore} from '../../stores/commandStore';
import {permittedRotations} from '../threeD/rotationPermissions';
import type {PhysicalComponent} from '../../types/pdm';

const wireColors:Record<string,string>={POWER:'#EF4444',CONTROL:'#A78BFA',SIGNAL:'#F59E0B',NEUTRAL:'#3B82F6',PE:'#22C55E'};

export function PropertiesInspector(){
  const commandBusy=useCommandStore(s=>s.pending||!!s.proposal);
  const state=useProjectStore();
  const {tool,measurement,measure}=useWorkspaceStore();
  const {pdm,cem,selectedObjectId:id,editorTransforms}=state;
  const part=pdm?.components.find(c=>c.cem_component_id===id||c.id===id);
  const electrical=cem?.components.find(c=>c.id===(part?.cem_component_id||id));
  const schematic=state.schematicData as SchematicGraphData|null;
  const wire=schematic?.wires.find(w=>w.id===id||w.conductor_id===id);
  const route=pdm?.routes.find(r=>r.id===id||r.conductor_id===id||r.net_id===id);
  const accessory=pdm?.accessories?.find(p=>p.id===id);
  const duct=pdm?.ducts?.find(p=>p.id===id);
  const rail=pdm?.rails.find(p=>p.id===id);
  useEffect(()=>{if(tool==='measure'&&part)measure(part.cem_component_id);},[tool,part?.cem_component_id,measure]);
  const rows=(values:Record<string,unknown>)=><dl className="property-list">{Object.entries(values).map(([key,value])=><div key={key}><dt>{key}</dt><dd>{String(value??'—')}</dd></div>)}</dl>;
  const commit=()=>state.commitEditorTransform();
  const pose=part?componentTransform(part,editorTransforms[part.cem_component_id]):null;
  const measured=measurement.map(key=>pdm?.components.find(c=>c.cem_component_id===key)).filter((p):p is NonNullable<typeof p>=>!!p);
  const centers=measured.map(p=>{const t=componentTransform(p,editorTransforms[p.cem_component_id]);return [t.x+p.width/2,t.y+p.height/2,t.z+p.depth/2];});
  const editable=!commandBusy&&canEditEngineering();
  const rotations=part?permittedRotations(electrical,part):[];
  return <aside aria-label="Properties inspector" className="properties-inspector">
    <div className="panel-heading">PROPERTIES <span>{id||'No selection'}</span></div>
    {tool==='measure'&&<section className="property-section measurement"><h3><Ruler size={14}/>Measure</h3><p>Select two components in a canvas or browser.</p>
      <div>{measurement.length?measurement.join(' → '):'No components selected'}</div>
      {centers.length===2&&rows({'Center distance':`${Math.hypot(...centers[0].map((v,i)=>v-centers[1][i])).toFixed(2)} mm`,'ΔX':`${Math.abs(centers[0][0]-centers[1][0]).toFixed(2)} mm`,'ΔY':`${Math.abs(centers[0][1]-centers[1][1]).toFixed(2)} mm`,'ΔZ':`${Math.abs(centers[0][2]-centers[1][2]).toFixed(2)} mm`})}
      <p>Distances use component centers in the current placement draft.</p></section>}
    {!id&&<div className="inspector-empty"><MousePointer2 size={26}/><strong>Select a design object</strong><p>Select in the browser, schematic, layout, assembly or BOM to inspect the same object here.</p></div>}
    {(part||electrical)&&<>
      <section className="property-section"><h3>{part?.name||electrical?.name}</h3>{rows({'Object ID':part?.cem_component_id||id,'Category':part?.category||electrical?.category,'Catalog part':electrical?.catalog_id,'Physical ID':part?.id})}</section>
      {part&&pose&&<section className="property-section"><h3>Placement <small>working PDM · mm</small></h3><div className="property-fields">{(['x','y','z'] as const).map(field=><label key={field}>{`${field.toUpperCase()} · mm`}<input type="number" aria-label={`Inspector ${field}`} value={Number(pose[field].toFixed(2))} step={state.editorGridMm} disabled={!editable||!!part.placement_locked}
        onChange={event=>{const value=Number(event.target.value);if(Number.isFinite(value)&&event.target.value!=='')state.updateEditorTransform(part.cem_component_id,{[field]:state.editorSnapEnabled?Math.round(value/state.editorGridMm)*state.editorGridMm:value});}}
        onBlur={commit} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}}/></label>)}</div>
        <button className="workspace-button" disabled={!editable||!!part.placement_locked} onClick={commit}>Apply position</button>
        <button className="workspace-button" disabled={!editable} onClick={()=>{
          if(proposeOperation({type:'SetPlacementLock',target:{cem_component_id:part.cem_component_id,pdm_component_id:part.id},parameters:{locked:!part.placement_locked}},['pdm']))void useCommandStore.getState().previewProposal();
        }}>{part.placement_locked?'Unlock placement':'Lock placement'}</button>
        <label>Rotation Z · °<select aria-label="Inspector rotation_deg" disabled={!editable||!!part.placement_locked||rotations.length<2} value={pose.rotation_deg}
          onChange={e=>{if(proposeOperation({type:'RotateComponent',target:{cem_component_id:part.cem_component_id,pdm_component_id:part.id},parameters:{rotation_deg:Number(e.target.value)}},['pdm']))void useCommandStore.getState().previewProposal();}}>
          {[...new Set([pose.rotation_deg,...rotations])].sort((a,b)=>a-b).map(angle=><option key={angle} value={angle}>{angle}°</option>)}</select></label>
        <label>Snap<input aria-label="Inspector snap" type="checkbox" checked={state.editorSnapEnabled} onChange={state.toggleEditorSnap}/></label>
        <label>Grid mm<input aria-label="Inspector grid mm" type="number" min="1" value={state.editorGridMm} onChange={e=>state.setEditorGridMm(Number(e.target.value))}/></label>
        <p>Save preserves the working draft. Recompute required for dirty routes and CAD. Rotation requires reviewed catalog permissions and mounting data.</p></section>}
      <section className="property-section"><h3>Specification</h3>{rows({'Width':`${part?.width??electrical?.width} mm`,'Height':`${part?.height??electrical?.height} mm`,'Depth':`${part?.depth??electrical?.depth} mm`,'Rated current':electrical?`${electrical.current_rating} A`:undefined,'Rail':part?.rail_id,'Heat loss':`${part?.heat_loss_watts??electrical?.heat_loss} W`})}<p>Catalog specifications are read-only.</p></section>
      {electrical&&<button className="workspace-button" disabled={!editable} onClick={()=>{
        if(proposeOperation({type:'RemoveComponent',target:{cem_component_id:electrical.id},parameters:{}},['cem','pdm','schematic']))
          void useCommandStore.getState().previewProposal();
      }}>Preview component removal</button>}
    </>}
    {wire&&<section className="property-section"><h3>Electrical connection</h3>{rows({'ID':wire.conductor_id||wire.id,'From':`${wire.from}:${wire.from_terminal}`,'To':`${wire.to}:${wire.to_terminal}`})}<label className="property-label">Wire label<input key={wire.id+wire.net_name} aria-label="Inspector net label" defaultValue={wire.net_name} disabled={!editable} onBlur={e=>{
      if(e.target.value!==wire.net_name&&proposeOperation({type:'UpdateSchematicLabel',target:{kind:'wire',id:wire.id},parameters:{label:e.target.value}},['schematic']))
        void useCommandStore.getState().commitProposal();
    }}/></label><label className="property-label">Wire class<select aria-label="Inspector wire class" value={wire.wire_class} disabled>{['POWER','CONTROL','SIGNAL','NEUTRAL','PE'].map(value=><option key={value} value={value}>{value}</option>)}</select></label><p>Edit electrical endpoints and conductor data using the schematic connection preview.</p></section>}
    {route&&<section className="property-section"><h3>Physical wire</h3>{rows({'Net':route.net_name,'Length':`${(route.geometry?.centerline_length_mm||route.length_mm).toFixed(1)} mm`,'Bends':route.bend_count,'Status':route.status||'Unresolved','Dimensions':route.dimension_source||'Legacy estimate'})}</section>}
    {duct&&<section className="property-section"><h3>{duct.label}</h3>{rows({'Catalog':duct.catalog_id,'Width':`${duct.width} mm`,'Height':`${duct.height} mm`,'Depth':`${duct.depth} mm`,'Duct fill':`${duct.capacity_pct}% / ${duct.max_fill_pct}%`,'Conductors':duct.route_ids.length})}<InfrastructureEditor key={duct.id} type="ModifyCableDuct" item={duct} length={duct.orientation==='VERTICAL'?duct.height:duct.width} dependents={pdm?.components??[]} disabled={!editable}/></section>}
    {rail&&<section className="property-section"><h3>{rail.label}</h3>{rows({'Length':`${rail.length} mm`,'Height':`${rail.profile_height} mm`,'Orientation':rail.orientation||'HORIZONTAL'})}<InfrastructureEditor key={rail.id} type="ModifyDINRail" item={rail} length={rail.length} dependents={pdm?.components.filter(c=>c.rail_id===rail.id)??[]} disabled={!editable}/></section>}
    {accessory&&<section className="property-section"><h3>{accessory.name}</h3>{rows({'Catalog':accessory.catalog_id,'Material':accessory.material,'Width':`${accessory.width} mm`,'Height':`${accessory.height} mm`,'Depth':`${accessory.depth} mm`})}</section>}
    {id&&!part&&!electrical&&!wire&&!route&&!accessory&&!duct&&!rail&&<section className="property-section"><h3>Design reference</h3>{rows({'ID':id})}<p>Open the relevant design view to inspect this reference.</p></section>}
  </aside>;
}

function InfrastructureEditor({type,item,length,dependents,disabled}:{type:'ModifyDINRail'|'ModifyCableDuct';item:{id:string;x:number;y:number;z:number};length:number;dependents:PhysicalComponent[];disabled:boolean}) {
  const [relocate,setRelocate]=useState(false);
  return <form aria-label="Infrastructure edit" onSubmit={e=>{
    e.preventDefault();const data=new FormData(e.currentTarget);
    const point=(prefix:string)=>({x:Number(data.get(prefix+'x')),y:Number(data.get(prefix+'y')),z:Number(data.get(prefix+'z'))});
    if(proposeOperation({type,target:{id:item.id},parameters:{position_mm:point(''),length_mm:Number(data.get('length')),
      relocations:relocate?dependents.map(c=>({target:{cem_component_id:c.cem_component_id,pdm_component_id:c.id},position_mm:point(c.id+':')})):[]}},['pdm']))void useCommandStore.getState().previewProposal();
  }}>
    <fieldset disabled={disabled}><legend>Edit in enclosure mm</legend>
      {(['x','y','z'] as const).map(k=><label key={k}>{k.toUpperCase()}<input aria-label={`Infrastructure ${k}`} name={k} type="number" step="any" required defaultValue={item[k]}/></label>)}
      <label>Length<input aria-label="Infrastructure length" name="length" type="number" step="any" min="0.001" required defaultValue={length}/></label>
      {!!dependents.length&&<label><input type="checkbox" checked={relocate} onChange={e=>setRelocate(e.target.checked)}/>Explicitly relocate dependent devices</label>}
      {relocate&&dependents.map(c=><fieldset key={c.id}><legend>{c.cem_component_id}</legend>{(['x','y','z'] as const).map(k=><label key={k}>{k}<input name={c.id+':'+k} aria-label={`Relocate ${c.cem_component_id} ${k}`} type="number" step="any" required defaultValue={c.position[k]}/></label>)}</fieldset>)}
      <button className="workspace-button" type="submit">Preview infrastructure edit</button>
      <p>Rail changes require explicit relocation of mounted devices. Recompute validates the complete duct network before Publish.</p>
    </fieldset>
  </form>;
}
