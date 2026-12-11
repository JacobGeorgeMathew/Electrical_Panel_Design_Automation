import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {useProjectStore} from './projectStore';
import {useCommandStore, canRevisePlacement} from './commandStore';
import {ApiError} from '../api/client';
import {documentFields} from './documentStore';
import {commitPlacement} from './operationActions';
import fixture from '../types/fixtures/document-v1.json';
import type {DocumentView} from '../types/document';
import {authorizeTestSession} from '../api/testLocalSession';

beforeEach(async()=>{
  await authorizeTestSession();
  useCommandStore.getState().clear();
  const view={...structuredClone(fixture),content_sha256:'a'.repeat(64)} as DocumentView;
  useProjectStore.setState({...documentFields(view),projectId:view.document.project_id,
    viewedRevisionId:null,isSaving:false,isGenerating:false,isLoadingProject:false,pendingRecovery:null,hasUnsavedChanges:false});
});
afterEach(()=>{vi.unstubAllGlobals();});
it('keeps preview transient and installs only server PDM; never calls routing',async()=>{
  const s=useProjectStore.getState(), c=s.pdm!.components[0], before=s.document;
  s.updateEditorTransform(c.cem_component_id,{x:140});s.updateEditorTransform(c.cem_component_id,{x:145});
  expect(useProjectStore.getState().document).toBe(before);
  expect(useProjectStore.getState().pdm).toBe(s.pdm);
  expect(useProjectStore.getState().hasUnsavedChanges).toBe(false);
  const result=structuredClone(before!);result.snapshots.pdm!.components[0].position.x=145;
  const fetch=vi.fn(async(_url:string,_options:RequestInit)=>new Response(JSON.stringify({result})));vi.stubGlobal('fetch',fetch);
  await commitPlacement();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetch.mock.calls[0][1]!.body as string).operations).toMatchObject([
    {type:'MoveComponent',parameters:{position_mm:{x:145}}}]);
  expect(useProjectStore.getState().pdm!.components[0].position.x).toBe(145);
  expect(useProjectStore.getState().editorTransforms).toEqual({});
});
it('rejects nonfinite transforms and unsupported rotation and keeps display changes engineering-free',()=>{
  const s=useProjectStore.getState(),c=s.pdm!.components[0];
  s.updateEditorTransform(c.cem_component_id,{x:NaN});s.updateEditorTransform(c.cem_component_id,{rotation_deg:90});
  s.toggleWireVisibility();s.toggleComponentVisibility(c.cem_component_id);s.toggleExplodedView();
  expect(useProjectStore.getState().editorTransforms).toEqual({});
  expect(useProjectStore.getState().document).toBe(s.document);
  expect(useCommandStore.getState().proposal).toBeNull();
});

it('lets an explicitly rejected move be corrected without losing the preview or retrying the old position',async()=>{
  const s=useProjectStore.getState(), c=s.pdm!.components[0], before=s.document;
  s.updateEditorTransform(c.cem_component_id,{x:-100});
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({error:{code:'OPERATION_PHYSICAL_CONSTRAINT',message:'Overlap'}}),{status:422})));
  await commitPlacement();
  const rejected=useCommandStore.getState().proposal!;
  expect(canRevisePlacement(useCommandStore.getState())).toBe(true);
  useCommandStore.getState().revisePlacement();
  expect(useProjectStore.getState().document).toBe(before);
  expect(useProjectStore.getState().editorTransforms[c.cem_component_id].x).toBe(-100);
  expect(useCommandStore.getState().proposal).toBeNull();
  s.updateEditorTransform(c.cem_component_id,{x:145});
  const result=structuredClone(before!);result.snapshots.pdm!.components[0].position.x=145;
  const fetch=vi.fn(async()=>new Response(JSON.stringify({result})));vi.stubGlobal('fetch',fetch);
  await commitPlacement();
  const options=fetch.mock.calls[0] as unknown as [string,RequestInit];
  expect(new Headers(options[1].headers).get('Idempotency-Key')).not.toBe(rejected.key);
  expect(JSON.parse(options[1].body as string).operations[0].parameters.position_mm.x).toBe(145);
  expect(useProjectStore.getState().pdm!.components[0].position.x).toBe(145);
});

it.each([[409,'DOCUMENT_CONFLICT'],[503,'DATABASE_UNAVAILABLE'],[0,'REQUEST_ABORTED'],[422,'INVALID_REQUEST']])(
  'retains the original proposal/key for non-placement rejection %s %s',(status,code)=>{
    const s=useProjectStore.getState(),c=s.pdm!.components[0];
    s.updateEditorTransform(c.cem_component_id,{x:140});
    const view=s.document!;
    useCommandStore.getState().propose({kind:'operations',projectId:s.projectId,key:'retain-key',request:{
      schema_version:'1.0.0',batch_id:'batch',document_id:view.document.document_id,
      base_sequence:view.document.document_sequence,expected_version:s.lockVersion,base_revision_id:view.document.base_revision_id,
      operations:[{type:'MoveComponent',operation_id:'move',origin:{kind:'MANUAL',actor_id:'test'},
        target:{cem_component_id:c.cem_component_id,pdm_component_id:c.id},parameters:{position_mm:{x:140,y:c.position.y,z:c.position.z}},
        preconditions:{snapshot_sha256:view.document.models.pdm!.sha256}}]}});
    useCommandStore.setState({error:new ApiError('Retained',Number(status),String(code))});
    const original=useCommandStore.getState().proposal;
    useCommandStore.getState().revisePlacement();
    expect(useCommandStore.getState().proposal).toBe(original);
  });
