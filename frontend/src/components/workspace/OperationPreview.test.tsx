import React,{act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {OperationPreview} from './OperationPreview';
import {useProjectStore} from '../../stores/projectStore';
import {useCommandStore} from '../../stores/commandStore';
import {useJobStore} from '../../stores/jobStore';
import {useWorkspaceStore} from '../../stores/workspaceStore';
import {documentFields} from '../../stores/documentStore';
import {ApiError} from '../../api/client';
import fixture from '../../types/fixtures/document-v1.json';
import request from '../../types/fixtures/operation-preview-v1.json';
import type {DocumentView} from '../../types/document';

(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{
  useCommandStore.getState().clear();
  const view={...structuredClone(fixture),content_sha256:'a'.repeat(64)} as DocumentView;
  useProjectStore.setState({...documentFields(view),projectId:'project-1',viewedRevisionId:null,
    isSaving:false,isGenerating:false,isLoadingProject:false,pendingRecovery:null,hasUnsavedChanges:false});
  useJobStore.setState({jobs:{},pending:{},tracking:{}});
  host=document.createElement('div');document.body.append(host);root=createRoot(host);
});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.restoreAllMocks();});
it('offers correction after a rejected move and keeps recompute blocked until the attempted position is resolved',()=>{
  useProjectStore.setState({editorTransforms:{QF001:{x:-100,y:150,z:20,rotation_deg:0}}});
  useCommandStore.getState().propose({kind:'operations',projectId:'project-1',key:'rejected',request:structuredClone(request) as any});
  useCommandStore.setState({error:new ApiError('Overlap',422,'OPERATION_PHYSICAL_CONSTRAINT')});
  act(()=>root.render(<OperationPreview/>));
  const buttons=()=>Array.from(host.querySelectorAll('button'));
  const recompute=buttons().find(b=>b.textContent==='Recompute panel design')!;
  expect(recompute.disabled).toBe(true);
  expect(host.textContent).toContain('Adjust or discard the retained proposal');
  const correction=buttons().find(b=>b.textContent==='Adjust rejected position')!;
  act(()=>correction.click());
  expect(useCommandStore.getState().proposal).toBeNull();
  expect(useProjectStore.getState().editorTransforms.QF001.x).toBe(-100);
  expect(recompute.disabled).toBe(true);
  act(()=>useProjectStore.getState().resetEditorDraft());
  expect(recompute.disabled).toBe(false);
});
it('offers visible explicit recompute and opens progress without publishing',()=>{
  const submit=vi.spyOn(useJobStore.getState(),'submit').mockResolvedValue();
  act(()=>root.render(<OperationPreview/>));
  const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Recompute panel design')!;
  act(()=>button.click());
  expect(submit).toHaveBeenCalledOnce();
  expect(useWorkspaceStore.getState().bottomTab).toBe('output');
});
