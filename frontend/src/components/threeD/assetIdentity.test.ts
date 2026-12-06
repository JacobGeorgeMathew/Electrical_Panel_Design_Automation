import { expect, it } from 'vitest';
import { Object3D } from 'three';
import { assetObjectId } from './assetIdentity';

it('picks the persistent PDM/STEP instance independent of mesh names and face numbers',()=>{
  const parent=new Object3D(), mesh=new Object3D();
  parent.userData={object_id:'PDM-C1',feature_id:'PDM-C1-BODY',model_version:'model-1'};
  parent.add(mesh); mesh.name='transient-face-991';
  expect(assetObjectId(mesh)).toBe('PDM-C1');
  mesh.name='other-face';
  expect(assetObjectId(mesh)).toBe('PDM-C1');
  expect(parent.userData.feature_id).toBe('PDM-C1-BODY');
});

it('retains legacy PDM extras and leaves unidentified meshes unselected',()=>{
  const mesh=new Object3D();
  expect(assetObjectId(mesh)).toBeNull();
  mesh.userData={pdm_component_id:'PDM-OLD'};
  expect(assetObjectId(mesh)).toBe('PDM-OLD');
});
