import { EditorTransform } from '../../stores/projectStore';
import { PhysicalComponent, DesignValidationPolicy, PhysicalDesignModel } from '../../types/pdm';
import {componentBounds, localToEnclosure, boundsOf, transformedBox, geometryToleranceMm as tolerance} from './orientedGeometry';

export type EditorWarning = {
  id: string;
  type: 'COLLISION' | 'CLEARANCE' | 'BOUNDARY' | 'ORIENTATION' | 'MOUNTING' | 'ACCESSIBILITY';
  componentIds: string[];
  message: string;
};

export function componentTransform(
  component: PhysicalComponent,
  draft?: EditorTransform,
): EditorTransform {
  return draft || {
    x: component.position.x,
    y: component.position.y,
    z: component.position.z,
    rotation_deg: component.rotation_deg || 0,
  };
}

/** Convert a centered Three.js group back to enclosure mm. Snapping an X
 * gesture must not move an untouched Y/Z coordinate or add plate offsets. */
export function transformFromGizmo(component: PhysicalComponent, current: EditorTransform,
  world: {x:number;y:number;z:number}, explodedZ: number, snap: boolean, gridMm: number): EditorTransform {
  const raw={x:world.x/.01-component.width/2,y:world.y/.01-component.height/2,
    z:(world.z-explodedZ)/.01-component.depth/2};
  const coordinate=(axis:'x'|'y'|'z')=>Math.abs(raw[axis]-current[axis])<1e-6 ? current[axis]
    : snap ? Math.round(raw[axis]/gridMm)*gridMm : raw[axis];
  return {x:coordinate('x'),y:coordinate('y'),z:coordinate('z'),rotation_deg:current.rotation_deg};
}

export function analyzeEditorGeometry(
  components: PhysicalComponent[],
  transforms: Record<string, EditorTransform>,
  enclosure: { width: number; height: number; depth: number },
  policy?: DesignValidationPolicy,
  pdm?: PhysicalDesignModel,
): EditorWarning[] {
  const warnings: EditorWarning[] = [];
  const boxes = components.flatMap(component => {
    const transform=componentTransform(component,transforms[component.cem_component_id]);
    const placed={...component,position:{x:transform.x,y:transform.y,z:transform.z},rotation_deg:transform.rotation_deg};
    try {return [{component:placed,transform,bounds:componentBounds(placed)}];}
    catch {warnings.push({id:`orientation:${component.cem_component_id}`,type:'ORIENTATION',componentIds:[component.cem_component_id],message:'Unsupported orientation or invalid device geometry.'}); return [];}
  });

  for (const { component, transform, bounds } of boxes) {
    const px=pdm?.mounting_plate_x??0, py=pdm?.mounting_plate_y??0;
    const x1=pdm ? Math.min(enclosure.width,px+(pdm.mounting_plate_width??enclosure.width-2*px)) : enclosure.width;
    const y1=pdm ? Math.min(enclosure.height,py+(pdm.mounting_plate_height??enclosure.height-2*py)) : enclosure.height;
    if (bounds.x0 < Math.max(0,px)-tolerance || bounds.y0 < Math.max(0,py)-tolerance || bounds.x1 > x1+tolerance || bounds.y1 > y1+tolerance
      || transform.z < (pdm?.mounting_plate_z??0) || transform.z + component.depth > enclosure.depth-(pdm?5:0)) {
      warnings.push({ id: `boundary:${component.cem_component_id}`, type: 'BOUNDARY',
        componentIds: [component.cem_component_id],
        message: `${component.cem_component_id} extends beyond the selected enclosure bounds.` });
    }
    if (pdm && component.mounting_constraint) {
      const m=component.mounting_constraint, p=localToEnclosure(component,m.local_anchor);
      const rail=pdm.rails.find(r=>r.id===component.rail_id);
      const invalid=m.interface==='DIN' ? !rail || (rail.orientation??'HORIZONTAL')!=='HORIZONTAL'
        || rail.profile_height!==35 || rail.profile_depth!==7.5
        || p.x<rail.x-tolerance || p.x>rail.x+rail.length+tolerance
        || Math.abs(p.y-rail.y-m.support_offset_y_mm)>tolerance
        || Math.abs(p.z-rail.z-rail.profile_depth-m.support_offset_z_mm)>tolerance
        : !!component.rail_id || Math.abs(p.z-pdm.mounting_plate_z-m.support_offset_z_mm)>tolerance;
      if(invalid)warnings.push({id:`mounting:${component.id}`,type:'MOUNTING',componentIds:[component.cem_component_id],message:'Device mounting datum does not lie on the declared support.'});
    }
    for (const access of component.access_envelopes??[]) {
      const a=boundsOf(transformedBox(component,access.local_min,access.local_max));
      const obstacles=boxes.filter(b=>b.component.id!==component.id).map(b=>b.bounds);
      obstacles.push(...(pdm?.ducts??[]).map(d=>({x0:d.x,y0:d.y,z0:d.z,x1:d.x+d.width,y1:d.y+d.height,z1:d.z+d.depth})));
      obstacles.push(...(pdm?.rails??[]).filter(r=>r.id!==component.rail_id).map(r=>({x0:r.x,y0:r.y,z0:r.z,x1:r.x+r.length,y1:r.y+r.profile_height,z1:r.z+r.profile_depth})));
      const invalid=(['x','y','z'] as const).some(k=>access.local_min[k]>=access.local_max[k])
        || a.x0< -tolerance || a.y0< -tolerance || a.z0< -tolerance
        || a.x1>enclosure.width+tolerance || a.y1>enclosure.height+tolerance || a.z1>enclosure.depth+tolerance
        || obstacles.some(b=>Math.min(a.x1,b.x1)-Math.max(a.x0,b.x0)>tolerance
          && Math.min(a.y1,b.y1)-Math.max(a.y0,b.y0)>tolerance && Math.min(a.z1,b.z1)-Math.max(a.z0,b.z0)>tolerance);
      if(invalid)warnings.push({id:`access:${component.id}`,type:'ACCESSIBILITY',componentIds:[component.cem_component_id],message:'Service access is obstructed or leaves the enclosure cavity.'});
    }
  }

  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i];
      const b = boxes[j];
      const gapX = Math.max(0, a.bounds.x0 - b.bounds.x1, b.bounds.x0 - a.bounds.x1);
      const gapY = Math.max(0, a.bounds.y0 - b.bounds.y1, b.bounds.y0 - a.bounds.y1);
      const clearance = Math.hypot(gapX, gapY);
      const overlapX=Math.min(a.bounds.x1,b.bounds.x1)-Math.max(a.bounds.x0,b.bounds.x0);
      const overlapY=Math.min(a.bounds.y1,b.bounds.y1)-Math.max(a.bounds.y0,b.bounds.y0);
      if (overlapX>0&&overlapY>0&&overlapX*overlapY>.01) {
        warnings.push({ id: `collision:${a.component.cem_component_id}:${b.component.cem_component_id}`,
          type: 'COLLISION', componentIds: [a.component.cem_component_id, b.component.cem_component_id],
          message: `${a.component.cem_component_id} overlaps ${b.component.cem_component_id}.` });
        continue;
      }

      let required = policy?.plate_clearance_mm ?? 20;
      if (a.component.rail_id && b.component.rail_id) {
        required = a.component.rail_id === b.component.rail_id ? (policy?.din_clearance_mm ?? 4) : 0;
      }
      if (required > 0 && clearance < required-1e-6) {
        warnings.push({ id: `clearance:${a.component.cem_component_id}:${b.component.cem_component_id}`,
          type: 'CLEARANCE', componentIds: [a.component.cem_component_id, b.component.cem_component_id],
          message: `${a.component.cem_component_id} is ${clearance.toFixed(1)} mm from ${b.component.cem_component_id}; required minimum is ${required} mm.` });
      }
    }
  }
  return warnings;
}
