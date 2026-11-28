import {expect,it} from 'vitest';
import contract from '../../../../backend/tests/fixtures/geometry_transforms/synthetic-orientation.json';
import type {ComponentRef} from '../../types/cem';
import type {PhysicalComponent} from '../../types/pdm';
import {permittedRotations} from './rotationPermissions';

it('enables only exact-version reviewed orthogonal permissions with matching mounting and terminal data',()=>{
  const engineering=structuredClone(contract),geometry=engineering.mounting.permitted_mountings.value[0].geometry.value;
  const e={component_version_id:'synthetic-version-1',mounting:'PLATE',engineering_contract:engineering} as unknown as ComponentRef;
  const p={mounting_constraint:geometry.constraint,access_envelopes:geometry.access_envelopes,
    terminals:[{id:'OUT',x:10,y:40,z:20}]} as unknown as PhysicalComponent;
  expect(permittedRotations(e,p)).toEqual([-90,0,90,180]);
  e.component_version_id=undefined;expect(permittedRotations(e,p)).toEqual([]);e.component_version_id='synthetic-version-1';
  p.terminals[0].x=11;expect(permittedRotations(e,p)).toEqual([]);p.terminals[0].x=10;
  engineering.mounting.permitted_orientations.state='UNVERIFIED';expect(permittedRotations(e,p)).toEqual([]);
  engineering.mounting.permitted_orientations.state='REVIEWED';
  engineering.mounting.permitted_orientations.value.push({x:0,y:0,z:45,unit:'deg',rotation_order:'XYZ'});
  expect(permittedRotations(e,p)).toEqual([-90,0,90,180]);
  p.mounting_constraint=undefined;expect(permittedRotations(e,p)).toEqual([]);
  e.mounting='DIN';engineering.mounting.permitted_mountings.value[0].code='DIN';geometry.constraint.interface='DIN';
  const din={...p,mounting_constraint:geometry.constraint} as PhysicalComponent;
  expect(permittedRotations(e,din)).toEqual([0]);
});
