import type {ComponentRef} from '../../types/cem';
import type {PhysicalComponent} from '../../types/pdm';
import {supportedRotations} from './orientedGeometry';

/** Advisory UI filter; the server loads and verifies the exact catalog pin. */
export function permittedRotations(component:ComponentRef|undefined,physical:PhysicalComponent):number[] {
  const contract=component?.engineering_contract,mounting=contract?.mounting;
  if(!component?.component_version_id||!mounting||mounting.permitted_mountings.state!=='REVIEWED'
    ||mounting.permitted_orientations.state!=='REVIEWED')return [];
  const geometry=mounting.permitted_mountings.value.find(m=>m.code===component.mounting)?.geometry;
  if(geometry?.state!=='REVIEWED'||JSON.stringify(geometry.value.constraint)!==JSON.stringify(physical.mounting_constraint)
    ||JSON.stringify(geometry.value.access_envelopes)!==JSON.stringify(physical.access_envelopes))return [];
  if(contract?.terminals?.length!==physical.terminals.length||!physical.terminals.every(t=>{
    const record=contract?.terminals?.find(r=>r.id===t.id)?.position;
    return record?.state==='REVIEWED'&&(['x','y','z'] as const).every(k=>record.value[k]===t[k]);
  }))return [];
  return [...new Set(mounting.permitted_orientations.value.filter(o=>o.x===0&&o.y===0
    &&(geometry.value.constraint.interface!=='DIN'||o.z===0)
    &&supportedRotations.includes(o.z as typeof supportedRotations[number])).map(o=>o.z))].sort((a,b)=>a-b);
}
