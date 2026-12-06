import React, {act} from 'react';
import {createRoot, type Root} from 'react-dom/client';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import fixture from '../../types/fixtures/document-v1.json';
import type {Artifact, DesignPackage} from '../../types/api';
import {useProjectStore} from '../../stores/projectStore';
import {useSelectionStore} from '../../stores/selectionStore';
import {ApiError} from '../../api/client';
import {ArtifactPanel} from './ArtifactPanel';
import {AssemblyHierarchy} from './AssemblyHierarchy';
const api = vi.hoisted(() => ({fetchRevision:vi.fn(), listArtifacts:vi.fn(), startCadJob:vi.fn(), fetchVerifiedArtifact:vi.fn(), fetchRevisionSchedule:vi.fn(), downloadFile:vi.fn(), fetchNativeCadCapability:vi.fn()}));
vi.mock('../../api/client', async original => ({...await original<typeof import('../../api/client')>(), fetchRevision:api.fetchRevision,
  startCadJob:api.startCadJob, fetchNativeCadCapability:api.fetchNativeCadCapability}));
vi.mock('../../api/artifacts', async original => ({...await original<typeof import('../../api/artifacts')>(), listArtifacts:api.listArtifacts, fetchVerifiedArtifact:api.fetchVerifiedArtifact, fetchRevisionSchedule:api.fetchRevisionSchedule}));
vi.mock('./useWorkspaceCommands', () => ({downloadFile:api.downloadFile}));
(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true;
let root:Root, host:HTMLDivElement, design:DesignPackage;
const asset = (patch:Partial<Artifact> = {}):Artifact => ({id:'A1', project_revision_id:'R1', status:'READY', type:'CAD_ASSEMBLY', file_format:'JSON',
  sha256:'a'.repeat(64), byte_size:300, url:'/api/artifacts/A1/content', generator_version:'panel-assembly-1', ...patch});
const flush = async () => {await act(async () => {await Promise.resolve();});};
const render = async () => {await act(async () => root.render(<ArtifactPanel/>));};
const button = (text:string) => Array.from(host.querySelectorAll<HTMLButtonElement>('button')).find(b => b.textContent === text)!;
const click = async (text:string) => {await act(async () => button(text).click());};
beforeEach(() => {
  vi.clearAllMocks();
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  const pdm = structuredClone(fixture.snapshots.pdm);
  pdm.validation_results = [];
  design = {revision_id:'R1', revision_no:1, output_status:'COMPLETE', output_manifest:{}, missing_outputs:[],
    pdm, validation_errors:[], is_stale:false, is_version_incompatible:false} as unknown as DesignPackage;
  useProjectStore.setState({projectId:'P1', currentRevisionId:'R1', currentRevisionNo:1, lockVersion:7,
    pdm:design.pdm, document:null, selectedObjectId:null, viewedRevisionId:null, hasUnsavedChanges:false,
    isLoadingProject:false, isSaving:false, pendingRecovery:null, revisions:[], artifacts:[], editorTransforms:{}});
  api.fetchRevision.mockImplementation(async () => design);
  api.listArtifacts.mockResolvedValue([asset()]);
  api.fetchVerifiedArtifact.mockResolvedValue(new Blob(['verified bytes']));
  api.fetchRevisionSchedule.mockResolvedValue(new Blob(['saved schedule']));
  api.fetchNativeCadCapability.mockResolvedValue({status:'AVAILABLE', code:'NATIVE_READY', message:'Native STEP export is available.', action:''});
  api.startCadJob.mockResolvedValue({id:'J1', project_revision_id:'R1', status:'PENDING'});
});
afterEach(() => {act(() => root.unmount()); host.remove(); vi.useRealTimers(); vi.restoreAllMocks();});

describe('revision artifacts and hierarchy', () => {
  it('selects PDM assembly objects through the shared normalized selection without changing models', async () => {
    await render(); const pdm = useProjectStore.getState().pdm;
    await act(async () => host.querySelector<HTMLButtonElement>('[aria-label="Select assembly PDM-QF001"]')!.click());
    expect(useProjectStore.getState().selectedObjectId).toBe('QF001');
    expect(useSelectionStore.getState().selectedId).toBe('QF001');
    expect(host.querySelector('[aria-label="Select assembly PDM-QF001"]')?.getAttribute('aria-pressed')).toBe('true');
    expect(useProjectStore.getState().pdm).toBe(pdm);
    expect(useProjectStore.getState().hasUnsavedChanges).toBe(false);
  });
  it('bounds hierarchy and disables saved nodes absent from the displayed PDM', () => {
    const model = {...design.pdm, components:[{...design.pdm.components[0],id:'historical-only'}]};
    act(() => root.render(<AssemblyHierarchy model={model}/>));
    expect(host.querySelector<HTMLButtonElement>('[aria-label="Select assembly historical-only"]')!.disabled).toBe(true);
    act(() => root.render(<AssemblyHierarchy model={{...model, components:Array(10001).fill(model.components[0])}}/>));
    expect(host.textContent).toContain('10,000 object limit');
    expect(host.querySelector('button')).toBeNull();
  });
  it('filters by revision, shows exact/preview and failure states, and verifies before downloading', async () => {
    api.listArtifacts.mockResolvedValue([asset(), asset({id:'GLB',url:'/api/artifacts/GLB/content',type:'NATIVE_PREVIEW',file_format:'GLB'}),
      asset({id:'BAD',status:'FAILED',url:null,error:{code:'NATIVE_KERNEL_UNAVAILABLE',message:'Native kernel is missing.'}}),
      asset({id:'FOREIGN',project_revision_id:'R2'}), asset({id:'UNSAFE',url:'https://hostile.example/model.step'})]);
    await render();
    expect(host.textContent).toContain('Tessellated preview');
    expect(host.textContent).toContain('NATIVE_KERNEL_UNAVAILABLE: Native kernel is missing.');
    expect(host.textContent).not.toContain('FOREIGN');
    expect(button('Download CAD_ASSEMBLY · JSON').disabled).toBe(false);
    const downloads = Array.from(host.querySelectorAll<HTMLButtonElement>('button')).filter(b => b.textContent === 'Download CAD_ASSEMBLY · JSON');
    expect(downloads[1].disabled).toBe(true); expect(downloads[2].disabled).toBe(true);
    await click('Download NATIVE_PREVIEW · GLB');
    expect(api.fetchVerifiedArtifact).toHaveBeenCalledWith(expect.objectContaining({id:'GLB'}),'R1',expect.any(AbortSignal));
    expect(api.downloadFile).toHaveBeenCalledWith(expect.any(Blob),'panel-r1-R1-NATIVE_PREVIEW.glb');
    expect(host.textContent).toContain('Wire and cut lengths are provisional');
  });
  it('allows original historical downloads and exact requests but blocks incompatible preview regeneration', async () => {
    design.is_stale = true; design.is_version_incompatible = true;
    useProjectStore.setState({viewedRevisionId:'R1'});
    await render();
    expect(host.textContent).toContain('Historical generator compatibility differs');
    expect(button('Request saved revision · GLB preview').disabled).toBe(true);
    await click('Request saved revision · STEP');
    expect(api.startCadJob).toHaveBeenCalledWith('P1',7,'STEP','R1');
    await click('Download CAD_ASSEMBLY · JSON'); expect(api.downloadFile).toHaveBeenCalled();
  });
  it('blocks job/document generation without complete outputs, assembly or clean physical scope', async () => {
    design.output_status = 'MISSING_OUTPUTS'; design.missing_outputs = ['CAD'];
    design.output_manifest = null;
    await render();
    expect(host.textContent).toContain('REVISION_OUTPUT_MISSING');
    expect(button('Request saved revision · STEP').disabled).toBe(true);
    expect(button('BOM · CSV').disabled).toBe(true);
    expect(button('Import STEP unavailable').disabled).toBe(true);
    design.output_status = 'COMPLETE'; design.output_manifest = {}; design.validation_errors = [{message:'collision'}] as any;
    await click('Refresh artifact states');
    expect(button('Request saved revision · STEP').disabled).toBe(true);
    expect(button('Request saved revision · GLB preview').disabled).toBe(true);
    design.validation_errors = []; api.listArtifacts.mockResolvedValue([]);
    await click('Refresh artifact states');
    expect(button('Request saved revision · STEP').disabled).toBe(true);
  });
  it('shows backend rejection codes and structured download errors', async () => {
    api.startCadJob.mockRejectedValue(new ApiError('A different adapter is required.',409,'GENERATOR_VERSION_UNAVAILABLE'));
    await render(); await click('Request saved revision · STEP');
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('GENERATOR_VERSION_UNAVAILABLE: A different adapter');
    api.fetchVerifiedArtifact.mockRejectedValue(new ApiError('Saved bytes are corrupt.',409,'ASSET_CORRUPT'));
    await click('Download CAD_ASSEMBLY · JSON');
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('ASSET_CORRUPT');
    expect(api.downloadFile).not.toHaveBeenCalled();
  });
  it('disables new STEP while the runtime is damaged and keeps saved downloads and GLB available', async () => {
    api.listArtifacts.mockResolvedValue([asset(), asset({id:'STEP', type:'NATIVE_STEP', file_format:'STEP', url:'/api/artifacts/STEP/content'})]);
    api.fetchNativeCadCapability.mockResolvedValueOnce({status:'DAMAGED', code:'NATIVE_RUNTIME_DAMAGED',
      message:'Runtime verification failed.', action:'Reinstall the pinned runtime.'});
    await render();
    expect(host.textContent).toContain('Reinstall the pinned runtime.');
    expect(button('Request saved revision · STEP').disabled).toBe(true);
    expect(button('Request saved revision · GLB preview').disabled).toBe(false);
    expect(button('Download NATIVE_STEP · STEP').disabled).toBe(false);
    await click('Verify native CAD');
    expect(api.fetchNativeCadCapability).toHaveBeenLastCalledWith(true, expect.any(AbortSignal));
    expect(button('Request saved revision · STEP').disabled).toBe(false);
  });
  it('uses explicit revision schedules and includes provisional limits', async () => {
    await render(); await click('Provisional wire cuts · CSV');
    expect(api.fetchRevisionSchedule).toHaveBeenCalledWith('P1','R1','wire-cut.csv',expect.any(AbortSignal));
    expect(api.downloadFile).toHaveBeenCalledWith(expect.any(Blob),'panel-r1-R1-wire-cut.csv');
    expect(host.textContent).toContain('do not release a manufacturing cut list');
  });
  it('polls pending artifacts and resumes discovery on reopen without submitting another job', async () => {
    vi.useFakeTimers(); api.listArtifacts.mockResolvedValueOnce([asset({status:'PENDING',url:null})]).mockResolvedValueOnce([asset({status:'FAILED',url:null,error:{code:'NATIVE_SWEEP_UNSUPPORTED',message:'Unsupported bend.'}})]);
    await render(); expect(button('Request saved revision · STEP').disabled).toBe(true);
    await act(async () => {await vi.advanceTimersByTimeAsync(2000);});
    expect(host.textContent).toContain('NATIVE_SWEEP_UNSUPPORTED');
    expect(api.listArtifacts).toHaveBeenCalledTimes(2);
    expect(api.startCadJob).not.toHaveBeenCalled();
  });
  it('fences late downloads and fetch responses after switching revisions', async () => {
    let resolve!:(blob:Blob) => void;
    api.fetchVerifiedArtifact.mockImplementation(() => new Promise<Blob>(r => {resolve = r;}));
    await render(); await click('Download CAD_ASSEMBLY · JSON');
    await act(async () => useProjectStore.setState({currentRevisionId:'R2', currentRevisionNo:2}));
    await act(async () => resolve(new Blob(['old']))); await flush();
    expect(api.downloadFile).not.toHaveBeenCalled();
    expect(host.textContent).not.toContain('CAD_ASSEMBLY · JSON · READY');
    expect(host.textContent).toContain('Revision response does not match');
  });
});
