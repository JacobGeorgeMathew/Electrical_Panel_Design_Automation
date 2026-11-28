import {describe,expect,it} from 'vitest';
import fixture from '../../../../backend/tests/fixtures/geometry_transforms/orthogonal-v1.json';
import type {PhysicalComponent,PhysicalDesignModel} from '../../types/pdm';
import {componentBounds,componentCorners,localToEnclosure,terminalAnchor} from './orientedGeometry';
import {analyzeEditorGeometry} from './editorGeometry';

function part(angle:number):PhysicalComponent {
  return {id:'PDM-A',cem_component_id:'A',name:'Synthetic',category:'TEST',position:{...fixture.position},
    ...fixture.dimensions,terminals:[fixture.terminal],rotation_deg:angle,zone_name:'GENERAL',heat_loss_watts:0,cad_model:'',color_hex:'#ffffff'};
}
const enclosure={width:400,height:500,depth:200};
const warnings=(p:PhysicalComponent[],pdm?:PhysicalDesignModel)=>analyzeEditorGeometry(p,{},enclosure,undefined,pdm).map(w=>w.type);

describe('shared backend/frontend enclosure-mm fixtures',()=>{
  for(const c of fixture.cases)it(`matches corners, terminal, bounds and contact at ${c.rotation_deg} degrees`,()=>{
    const p=part(c.rotation_deg);
    componentCorners(p).forEach((point,i)=>Object.values(point).forEach((value,k)=>expect(Math.abs(value-c.corners[i][k])).toBeLessThanOrEqual(fixture.tolerance_mm)));
    Object.values(terminalAnchor(p,'T1')).forEach((value,k)=>expect(Math.abs(value-c.anchor[k])).toBeLessThanOrEqual(fixture.tolerance_mm));
    const bounds=componentBounds(p),b={...p,id:'PDM-B',cem_component_id:'B',position:{...p.position,x:p.position.x+bounds.x1-bounds.x0}};
    expect(warnings([p,b])).toEqual(['CLEARANCE']);
    b.position.x-=.01;expect(warnings([p,b])).toContain('COLLISION');
  });
  for(const angle of fixture.rejected_angles)it(`rejects ${angle}`,()=>{
    expect(()=>componentCorners(part(angle))).toThrow();expect(warnings([part(angle)])).toEqual(['ORIENTATION']);
  });
  for(const angle of [-90,0,90,180])it(`checks plate offsets, depth, mounting and access for ${angle}`,()=>{
    const p=part(angle),b=componentBounds(p);p.position.x+=25-b.x0;
    const pdm={mounting_plate_x:25,mounting_plate_y:30,mounting_plate_z:20,mounting_plate_width:350,mounting_plate_height:440,rails:[],ducts:[]} as unknown as PhysicalDesignModel;
    expect(warnings([p],pdm)).toEqual([]);
    p.position.x-=.001;expect(warnings([p],pdm)).toContain('BOUNDARY');p.position.x+=.001;
    p.mounting_constraint={interface:'DIN',local_anchor:{x:10,y:20,z:0},support_offset_y_mm:17.5,support_offset_z_mm:2};p.rail_id='R';
    const a=localToEnclosure(p,p.mounting_constraint.local_anchor);
    pdm.rails=[{id:'R',label:'R',x:25,y:a.y-17.5,z:a.z-7.5-2,length:350,profile_height:35,profile_depth:7.5}];
    expect(warnings([p],pdm)).toEqual([]);pdm.rails[0].y+=.001;expect(warnings([p],pdm)).toContain('MOUNTING');
    p.mounting_constraint=undefined;p.position.z=20;
    p.access_envelopes=[{local_min:{x:0,y:0,z:60},local_max:{x:20,y:40,z:80}}];
    const other={...p,id:'PDM-B',cem_component_id:'B',position:{...p.position,z:80},access_envelopes:undefined};
    expect(warnings([p,other],pdm)).toContain('ACCESSIBILITY');other.position.z=100;
    expect(warnings([p,other],pdm)).not.toContain('ACCESSIBILITY');
    p.position.z=19.99;expect(warnings([p],pdm)).toContain('BOUNDARY');
    p.position.z=135.01;expect(warnings([p],pdm)).toContain('BOUNDARY');expect(warnings([p],pdm)).toContain('ACCESSIBILITY');
  });
});
