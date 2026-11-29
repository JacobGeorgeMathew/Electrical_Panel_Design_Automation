import React, {act} from 'react';
import {createRoot, type Root} from 'react-dom/client';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {useProjectStore} from '../../stores/projectStore';
import fixture from '../../types/fixtures/document-v1.json';
import {useWorkspaceCommands} from './useWorkspaceCommands';
import {BOMTable} from '../bom/BOMTable';

(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true;
let host:HTMLDivElement, root:Root;
function ExportCommands() {
  const commands = useWorkspaceCommands(() => {});
  return <>{(['exportGLB','exportCAD','exportSTEP'] as const).map(key =>
    <button key={key} disabled={commands[key].disabled} onClick={commands[key].run}>{key}</button>)}</>;
}
beforeEach(() => {
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  vi.stubGlobal('fetch',vi.fn());
  useProjectStore.setState({projectId:'P', currentRevisionId:'OLD', viewedRevisionId:'OLD', currentRevisionNo:1,
    activeTab:'bom', document:null, publishedDesign:null, cem:fixture.snapshots.cem as any, pdm:fixture.snapshots.pdm as any,
    editorTransforms:{}, pendingRecovery:null, isSaving:false, isGenerating:false, isLoadingProject:false});
});
afterEach(() => {act(() => root.unmount()); host.remove(); vi.unstubAllGlobals();});

it.each(['exportGLB','exportCAD','exportSTEP'])('%s opens revision-aware artifact review without initiating a download or job', key => {
  act(() => root.render(<ExportCommands/>));
  act(() => Array.from(host.querySelectorAll('button')).find(b => b.textContent === key)!.click());
  expect(useProjectStore.getState().activeTab).toBe('documentation');
  expect(useProjectStore.getState().viewedRevisionId).toBe('OLD');
  expect(fetch).not.toHaveBeenCalled();
});
it('BOM script shortcut preserves the historical revision and opens managed artifact review', () => {
  act(() => root.render(<BOMTable/>));
  act(() => Array.from(host.querySelectorAll('button')).find(b => b.textContent === 'Saved FreeCAD script…')!.click());
  expect(useProjectStore.getState().activeTab).toBe('documentation');
  expect(useProjectStore.getState().viewedRevisionId).toBe('OLD');
  expect(fetch).not.toHaveBeenCalled();
});
