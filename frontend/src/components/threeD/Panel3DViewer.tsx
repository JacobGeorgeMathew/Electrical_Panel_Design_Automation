import React, { useEffect, useMemo, useRef, useState } from 'react';
import { DesignViewport, type DesignViewportHandle } from '../common/DesignViewport';
import { AssetObject } from './AssetObject';
import { PanelAssembly, PrimitiveMesh, WireMesh } from './PanelAssembly';
import { ApiError, assetUrl, fetchAssemblyPreview } from '../../api/client';
import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls, Text, TransformControls } from '@react-three/drei';
import { useProjectStore } from '../../stores/projectStore';
import { AlertTriangle, Box, Eye, EyeOff, Layers, MousePointer2, Redo2, Rotate3D, RotateCcw,
  Sparkles, Undo2, Move3D } from 'lucide-react';
import * as THREE from 'three';
import { fitPanelCamera } from './cameraFit';
import { analyzeEditorGeometry, componentTransform, transformFromGizmo } from './editorGeometry';
import {OperationPreview} from '../workspace/OperationPreview';
import {canEditEngineering} from '../../stores/operationActions';
import {useCommandStore} from '../../stores/commandStore';
import {useWorkspaceStore} from '../../stores/workspaceStore';
import {ViewportCameraControls} from '../workspace/ViewportCameraControls';
import type { PanelPrimitive, PhysicalComponent } from '../../types/pdm';
import {viewerLabelFont} from './viewerText';

export const ResponsiveCamera: React.FC<{ width: number; height: number; depth: number }> = ({ width, height, depth }) => {
  const { camera, size, controls, invalidate } = useThree();
  const pose=useWorkspaceStore(state=>state.cameraPose);
  const command=useWorkspaceStore(state=>state.cameraCommand);
  const fitSequence=useRef(0);if(command?.action==='fit')fitSequence.current=command.sequence;
  React.useEffect(() => {
    if (size.width < 1 || size.height < 1) return;
    const fit = fitPanelCamera({ width, height, depth }, size.width / size.height, 45);
    const distance=Math.hypot(...fit.position.map((v,i)=>v-fit.center[i]));
    const positions={front:[fit.center[0],fit.center[1],fit.center[2]+distance],top:[fit.center[0],fit.center[1]+distance,fit.center[2]+.001],right:[fit.center[0]+distance,fit.center[1],fit.center[2]],isometric:fit.position};
    camera.position.set(...positions[pose] as [number,number,number]);
    const orbit=controls as unknown as {target?:THREE.Vector3;update?:()=>void}|undefined;
    orbit?.target?.set(...fit.center);orbit?.update?.();
    camera.lookAt(...fit.center);
    camera.near = 0.01;
    camera.far = Math.max(width, height, depth) * 20;
    camera.updateProjectionMatrix();
    invalidate?.();
  }, [camera, size.width, size.height, width, height, depth, pose, fitSequence.current, controls]);
  React.useEffect(()=>useWorkspaceStore.subscribe((state,previous)=>{
    const next=state.cameraCommand;
    if(next===previous.cameraCommand||useProjectStore.getState().activeTab!=='threeD'||!next||!['zoom-in','zoom-out'].includes(next.action))return;
    const target=new THREE.Vector3(width/2,height/2,depth/2);
    const orbit=controls as unknown as {target?:THREE.Vector3;update?:()=>void}|undefined;
    if(orbit?.target)target.copy(orbit.target);
    camera.position.sub(target).multiplyScalar(next.action==='zoom-in'?.8:1.25).add(target);
    camera.updateProjectionMatrix();orbit?.update?.();invalidate?.();
  }),[camera,controls,width,height,depth,invalidate]);
  return null;
};

type ComponentMeshProps = {
  comp: PhysicalComponent;
  transform: { x: number; y: number; z: number; rotation_deg: number };
  isSelected: boolean;
  isHovered: boolean;
  exploded: boolean;
  hidden: boolean;
  mode: 'translate' | 'rotate' | null;
  snapEnabled: boolean;
  gridMm: number;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
  onTransform: (id: string, transform: { x: number; y: number; z: number; rotation_deg: number }) => void;
  onCommit: () => void;
};

const ComponentMesh: React.FC<ComponentMeshProps> = ({ comp, transform, isSelected, isHovered, exploded, hidden,
  mode, snapEnabled, gridMm, onSelect, onHover, onTransform, onCommit }) => {
  // Drei's TransformControls expects a mutable ref whose current value is non-null.
  // React attaches the group before the selected gizmo is rendered.
  const groupRef = useRef<THREE.Group>(null!);
  const scale = 0.01;
  const w = comp.width * scale;
  const h = comp.height * scale;
  const d = comp.depth * scale;
  const explodedZOffset = exploded ? (comp.category === 'MCCB' ? 1.5 : 0.8) : 0;
  const position: [number, number, number] = [
    (transform.x + comp.width / 2) * scale,
    (transform.y + comp.height / 2) * scale,
    (transform.z + comp.depth / 2) * scale + explodedZOffset,
  ];

  const updateFromGizmo = () => {
    const group = groupRef.current;
    if (!group) return;
    onTransform(comp.cem_component_id, transformFromGizmo(comp, transform,
      group.position, explodedZOffset, snapEnabled, gridMm));
  };

  return (
    <>
      <group ref={groupRef} position={position} rotation={[0, 0, THREE.MathUtils.degToRad(transform.rotation_deg)]} visible={!hidden}>
        <group
          onClick={(event) => { event.stopPropagation(); onSelect(comp.cem_component_id); }}
          onPointerOver={(event) => { event.stopPropagation(); onHover(comp.cem_component_id); }}
          onPointerOut={() => onHover(null)}>
          {comp.geometry?.length ? <group position={[-w/2,-h/2,-d/2]}>{comp.geometry.map(p=><PrimitiveMesh key={p.id} primitive={p}/>)}</group> : comp.preview_asset?.status === 'READY' && comp.preview_asset.url ?
            <AssetObject url={assetUrl(comp.preview_asset.url)} scale={10}
              fallback={<mesh><boxGeometry args={[w,h,d]}/><meshStandardMaterial color={comp.color_hex}/></mesh>}/> :
            <mesh><boxGeometry args={[w,h,d]}/><meshStandardMaterial color={comp.color_hex} metalness={0.4} roughness={0.3}/></mesh>}
          {(isSelected || isHovered) && <mesh><boxGeometry args={[w*1.02,h*1.02,d*1.02]}/>
            <meshBasicMaterial color={isSelected?'#3B82F6':'#60A5FA'} wireframe/></mesh>}
        </group>
        <Text font={viewerLabelFont} position={[0, 0, d / 2 + 0.01]} fontSize={Math.min(w * 0.25, 0.12)} color="#FFFFFF"
          anchorX="center" anchorY="middle">{comp.cem_component_id}</Text>
      </group>
      {isSelected && mode && !hidden && (
        <TransformControls object={groupRef} mode={mode} size={0.8}
          translationSnap={snapEnabled ? gridMm * scale : null}
          rotationSnap={snapEnabled ? THREE.MathUtils.degToRad(15) : null}
          onObjectChange={updateFromGizmo} onMouseUp={onCommit} />
      )}
    </>
  );
};

const snapValue = (value: number, enabled: boolean, step: number) =>
  enabled ? Math.round(value / step) * step : value;

export const Panel3DViewer: React.FC<{embedded?:boolean}> = ({embedded=false}) => {
  const commandBusy=useCommandStore(s=>s.pending||!!s.proposal);
  const viewportRef=useRef<DesignViewportHandle>(null);
  const [drawer,setDrawer]=useState<'tree'|'properties'|null>(null);
  const {
    pdm, selectedObjectId, selectObject, hoveredObjectId, hoverObject, explodedView,
    toggleExplodedView, wireVisibility, toggleWireVisibility,
    editorTransforms, editorHiddenComponentIds, editorMode, editorSnapEnabled, editorGridMm,
    setEditorMode, toggleEditorSnap, setEditorGridMm, document,
    toggleComponentVisibility, updateEditorTransform, commitEditorTransform,
    undoEditorTransform, redoEditorTransform, resetEditorDraft, artifacts, setActiveTab, cadJobStatus, designStale,
    hasUnsavedChanges, currentRevisionId, cadData, viewedRevisionId, projectId,
  } = useProjectStore();

  const [showArtifact,setShowArtifact] = useState(false);
  const [doorOpen,setDoorOpen] = useState(true);
  const [showCovers,setShowCovers] = useState(false);
  const [showBody,setShowBody] = useState(true);
  const [assembly, setAssembly] = useState<{key: string; primitives?: PanelPrimitive[]; stale?: boolean} | null>(null);
  const [assemblyAttempt, setAssemblyAttempt] = useState(0);
  const workingDraft = !!document && !viewedRevisionId;
  const savedPdm = workingDraft ? document.snapshots.pdm : null;
  const pdmHash = savedPdm && (savedPdm.accessories?.length || Object.keys(savedPdm.construction ?? {}).length)
    ? document?.document.models.pdm?.sha256 : undefined;
  const assemblyKey = pdmHash ? `${projectId}/${pdmHash}/${assemblyAttempt}` : null;
  useEffect(() => {
    if (!pdmHash || !assemblyKey) return;
    const request = new AbortController();
    fetchAssemblyPreview(projectId, pdmHash, request.signal).then(({primitives}) => {
      if (!request.signal.aborted) setAssembly({key: assemblyKey, primitives});
    }).catch((error: unknown) => {
      if (!request.signal.aborted) setAssembly({key: assemblyKey,
        stale: error instanceof ApiError && error.code === 'ASSEMBLY_PREVIEW_STALE'});
    });
    return () => request.abort();
  }, [projectId, pdmHash, assemblyKey]);
  const workingAssembly = assembly?.key === assemblyKey ? assembly : null;
  const primitives: PanelPrimitive[] | undefined = workingDraft ? workingAssembly?.primitives : cadData?.primitives;
  const hasAssembly = primitives?.some(part => part.assembly_group);
  const preview = artifacts.find(a=>a.type==='NATIVE_PREVIEW'&&a.status==='READY') ||
    artifacts.find(a=>a.file_format==='GLB'&&a.status==='READY');
  useEffect(()=>setShowArtifact(false),[currentRevisionId,designStale,editorTransforms]);
  const warnings = useMemo(() => pdm ? analyzeEditorGeometry(pdm.components, editorTransforms,
    { width: pdm.enclosure_width, height: pdm.enclosure_height, depth: pdm.enclosure_depth },pdm.validation_policy,pdm) : [], [pdm, editorTransforms]);
  const selectedComponent = pdm?.components.find((component) =>
    component.cem_component_id === selectedObjectId || component.id === selectedObjectId) || null;
  const selectedId = selectedComponent?.cem_component_id;
  const selectedTransform = selectedComponent ? componentTransform(selectedComponent, editorTransforms[selectedComponent.cem_component_id]) : null;
  const hasDraftEdits = Object.keys(editorTransforms).length > 0;
  const selectedDuct=pdm?.ducts?.find(d=>d.id===selectedObjectId);
  const selectedAccessory=pdm?.accessories?.find(a=>a.id===selectedObjectId);

  if (!pdm) {
    return <div className="p-12 text-center text-slate-500 font-mono text-sm">No 3D panel model loaded. Click "Generate Design" to create the 3D panel.</div>;
  }

  const scale = 0.01;
  const encW = pdm.enclosure_width * scale;
  const encH = pdm.enclosure_height * scale;
  const encD = pdm.enclosure_depth * scale;

  const updateNumeric = (field: 'x' | 'y' | 'z' | 'rotation_deg', value: number) => {
    if (!selectedComponent) return;
    const step = field === 'rotation_deg' ? 15 : editorGridMm;
    updateEditorTransform(selectedComponent.cem_component_id, {
      [field]: snapValue(value, editorSnapEnabled, step),
    });
  };

  return (
    <div className={embedded?"workspace-viewer":"flex flex-1 min-h-0 min-w-0 flex-col h-full overflow-y-auto bg-slate-950 p-3 md:p-4 space-y-3"}>
      <OperationPreview/>
      <div data-viewer-chrome className="flex flex-wrap items-center justify-between gap-3 bg-slate-900 border border-slate-800 p-3 rounded-2xl">
        <div className="flex min-w-0 items-center gap-3">
          <div className="p-2 bg-blue-500/10 text-blue-400 rounded-xl"><Box className="w-5 h-5" /></div>
          <div>
            <h3 className="text-sm font-bold text-slate-200">3D Assembly Editor</h3>
            <p className="text-xs text-slate-400">React Three Fiber • select, inspect, move and rotate PDM components</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button onClick={() => setEditorMode('select')} aria-pressed={editorMode === 'select'} title="Select components"
            className={`editor-tool ${editorMode === 'select' ? 'editor-tool-active' : ''}`}><MousePointer2 className="h-3.5 w-3.5" />Select</button>
          <button onClick={() => setEditorMode('translate')} aria-pressed={editorMode === 'translate'} title="Move selected component"
            className={`editor-tool ${editorMode === 'translate' ? 'editor-tool-active' : ''}`}><Move3D className="h-3.5 w-3.5" />Move</button>
          <button disabled aria-pressed={false} title="Rotation is unsupported by physical routing"
            className={`editor-tool ${editorMode === 'rotate' ? 'editor-tool-active' : ''}`}><Rotate3D className="h-3.5 w-3.5" />Rotate</button>
          <button type="button" aria-label="Open 3D panel fullscreen" onClick={()=>void viewportRef.current?.enterFullscreen()} className="editor-tool">Fullscreen</button>
          <button onClick={toggleEditorSnap} aria-pressed={editorSnapEnabled} className={`editor-tool ${editorSnapEnabled ? 'editor-tool-active' : ''}`}>Snap {editorSnapEnabled ? 'On' : 'Off'}</button>
          <label className="flex items-center gap-1.5 rounded-lg border border-slate-700 px-2 py-1.5 text-slate-300">
            Grid <input aria-label="Snap grid in millimeters" type="number" min="1" max="100" value={editorGridMm}
              onChange={(event) => setEditorGridMm(Number(event.target.value))} className="w-12 bg-slate-950 text-center text-slate-100 outline-none" /> mm
          </label>
          <button onClick={undoEditorTransform} disabled={!document||!canEditEngineering()} title="Undo transform" className="editor-tool disabled:opacity-40"><Undo2 className="h-3.5 w-3.5" />Undo</button>
          <button onClick={redoEditorTransform} disabled={!document||!canEditEngineering()} title="Redo transform" className="editor-tool disabled:opacity-40"><Redo2 className="h-3.5 w-3.5" />Redo</button>
          <button onClick={toggleExplodedView} aria-pressed={explodedView} className="editor-tool"><Sparkles className="h-3.5 w-3.5" />Explode</button>
          <button onClick={toggleWireVisibility} aria-pressed={wireVisibility} className="editor-tool"><Layers className="h-3.5 w-3.5" />Routes</button>
          <button onClick={resetEditorDraft} disabled={!hasDraftEdits} title="Discard local editor changes" className="editor-tool disabled:opacity-40"><RotateCcw className="h-3.5 w-3.5" />Reset</button>
        </div>
      </div>

      <div className={embedded?"viewer-options":"flex flex-wrap items-center gap-3 text-xs text-slate-400"}>
        <button className="editor-tool" disabled={!primitives?.some(part => part.assembly_group === 'DOOR')}
          aria-pressed={doorOpen} onClick={()=>{setShowArtifact(false);setDoorOpen(v=>!v);}}>{doorOpen?'Close door':'Open door'}</button>
        <button className="editor-tool" disabled={!primitives?.some(part => part.assembly_group === 'DUCT_COVER')}
          aria-pressed={showCovers} onClick={()=>{setShowArtifact(false);setShowCovers(v=>!v);}}>{showCovers?'Remove duct covers':'Fit duct covers'}</button>
        <button className="editor-tool" disabled={!primitives?.some(part => part.assembly_group === 'ENCLOSURE')}
          aria-pressed={showBody} onClick={()=>{setShowArtifact(false);setShowBody(v=>!v);}}>{showBody?'Hide cabinet body':'Show cabinet body'}</button>
        {assemblyKey && !workingAssembly && <span role="status">Loading cabinet assembly…</span>}
        {workingAssembly && !workingAssembly.primitives && <span role="status">{workingAssembly.stale
          ? 'The saved layout changed. Reopen the project to view its cabinet.'
          : <>Cabinet assembly could not load. <button className="editor-tool" onClick={() => setAssemblyAttempt(attempt => attempt + 1)}>Retry cabinet preview</button></>}</span>}
        <button className="editor-tool disabled:opacity-40" disabled={!preview?.url || designStale || hasUnsavedChanges || hasDraftEdits}
          onClick={()=>setShowArtifact(v=>!v)}>{showArtifact?'Return to assembly editor':'View saved GLB'}</button>
        <button className="editor-tool disabled:opacity-40" onClick={() => setActiveTab('documentation')}
          disabled={!currentRevisionId}>CAD jobs & documentation</button>
        <span role="status">{cadJobStatus==='PENDING'?'Generating preview…':showArtifact?'Saved revision GLB preview':preview?'Saved preview ready':'Saved preview unavailable'}</span>
        {preview?.url && <button className="text-blue-300 underline" onClick={() => setActiveTab('documentation')}>Saved GLB downloads…</button>}
        {pdm.components.some(c=>c.preview_asset&&c.preview_asset.status!=='READY')&&<span className="text-amber-300">Some component assets are unavailable; showing their bounds.</span>}
      </div>
      {!embedded&&!pdm.ducts?.length&&<div className="text-xs text-amber-300">This saved revision predates the detailed enclosure and duct layout. Generate Design to create a new revision.</div>}
      {!embedded&&designStale && <div role="status" className="rounded border border-amber-800 bg-amber-950/40 p-2 text-xs text-amber-200">Showing the last saved design. Generate the current requirements to refresh geometry and exports.</div>}
      {!embedded&&hasDraftEdits && (
        <div role="status" className="flex items-start gap-2 rounded-xl border border-amber-700 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>Draft placement reroutes on release using saved connectivity. Saved project revisions, BOM and FreeCAD exports change only after Generate Design.</span>
        </div>
      )}

      <div data-viewer-chrome className="flex gap-2 xl:hidden"><button className="editor-tool" onClick={()=>setDrawer(v=>v==='tree'?null:'tree')}>Components</button><button className="editor-tool" onClick={()=>setDrawer(v=>v==='properties'?null:'properties')}>Properties</button></div>
      <div className="viewer-grid relative grid flex-1 min-h-0 grid-cols-1 grid-rows-1 gap-3 overflow-hidden xl:grid-cols-[220px_minmax(0,1fr)_280px] xl:grid-rows-1">
        {!embedded&&<aside className={`${drawer==='tree'?'block':'hidden xl:block'} absolute left-0 top-0 z-40 h-full w-64 xl:static xl:w-auto min-h-0 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900 p-3`} aria-label="Component tree">
          <h4 className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-300">Component tree ({pdm.components.length})</h4>
          <ul className="space-y-1">
            {pdm.components.map((component) => {
              const id = component.cem_component_id;
              const selected = selectedId === id;
              const hidden = editorHiddenComponentIds.includes(id);
              return <li key={component.id} className={`flex items-center gap-1 rounded-lg ${selected ? 'bg-blue-900/60' : 'hover:bg-slate-800'}`}>
                <button onClick={() => selectObject(id)} className="min-w-0 flex-1 truncate px-2 py-1.5 text-left text-xs text-slate-200" title={`${component.name} (${id})`}>
                  <span className="block truncate">{component.name}</span><span className="font-mono text-[10px] text-slate-500">{id}</span>
                </button>
                <button onClick={() => toggleComponentVisibility(id)} aria-label={`${hidden ? 'Show' : 'Hide'} ${id}`} title={hidden ? 'Show component' : 'Hide component'} className="p-2 text-slate-400 hover:text-white">
                  {hidden ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                </button>
              </li>;
            })}
          </ul>
          <h4 className="mb-2 mt-4 text-xs font-bold uppercase text-slate-300">Cabinet and accessories</h4>
          <ul className="space-y-1">{(pdm.accessories||[]).map(a=><li key={a.id}><button onClick={()=>selectObject(a.id)} className={`w-full rounded px-2 py-1 text-left text-xs ${selectedObjectId===a.id?'bg-blue-900 text-white':'text-slate-300 hover:bg-slate-800'}`}>{a.name}</button></li>)}</ul>
          <h4 className="mb-2 mt-4 text-xs font-bold uppercase text-slate-300">Wiring ducts</h4>
          <ul className="space-y-1">{(pdm.ducts||[]).map(d=><li key={d.id}><button onClick={()=>selectObject(d.id)} className={`w-full rounded px-2 py-1 text-left text-xs ${selectedObjectId===d.id?'bg-blue-900 text-white':'text-slate-300 hover:bg-slate-800'}`}>{d.label}<span className="block text-[10px] text-slate-500">{d.capacity_pct.toFixed(1)}% fill · {d.route_ids.length} wires</span></button></li>)}</ul>
        </aside>}

        <div className="viewer-canvas relative min-h-0 min-w-0 overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
          <DesignViewport controlRef={viewportRef} name="3D panel">
          <Canvas camera={{ fov: 45, near: 0.01, far: Math.max(encW, encH, encD) * 20 }} className="h-full w-full">
            <ResponsiveCamera width={encW} height={encH} depth={doorOpen&&pdm.accessories?.length?encD+encW*.7:encD} />
            <ambientLight intensity={0.7} />
            <directionalLight position={[10, 10, 10]} intensity={1.2} />
            <pointLight position={[-10, -10, 5]} intensity={0.5} />
            <OrbitControls makeDefault target={[encW / 2, encH / 2, encD / 2]} />
            {showArtifact && preview?.url ? <AssetObject url={assetUrl(preview.url)} scale={10}
              onSelect={id=>selectObject(pdm.components.find(c=>c.id===id)?.cem_component_id ||
                pdm.routes.find(r=>r.id===id)?.conductor_id || id)}/> : <>
            {primitives && hasAssembly ? <PanelAssembly pdm={pdm} primitives={primitives}
              doorOpen={doorOpen} showCovers={showCovers} showBody={showBody} selectedId={selectedObjectId} onSelect={selectObject}/> : <>
            <mesh position={[encW / 2, encH / 2, encD / 2]}>
              <boxGeometry args={[encW, encH, encD]} />
              <meshStandardMaterial color="#1E293B" wireframe transparent opacity={0.3} />
            </mesh>
            <mesh position={[(pdm.mounting_plate_x + (pdm.mounting_plate_width ?? pdm.enclosure_width - 60) / 2) * scale,
              (pdm.mounting_plate_y + (pdm.mounting_plate_height ?? pdm.enclosure_height - 60) / 2) * scale,
              (pdm.mounting_plate_z + 1.5) * scale]}>
              <boxGeometry args={[(pdm.mounting_plate_width ?? pdm.enclosure_width - 60) * scale,
                (pdm.mounting_plate_height ?? pdm.enclosure_height - 60) * scale, 0.03]} />
              <meshStandardMaterial color="#64748B" metalness={0.8} roughness={0.2} />
            </mesh>
            {pdm.rails.map((rail) => <mesh key={rail.id}
              position={[(rail.x + rail.length / 2) * scale, (rail.y + rail.profile_height / 2) * scale,
                (rail.z + rail.profile_depth / 2) * scale]}>
              <boxGeometry args={[rail.length * scale, rail.profile_height * scale, rail.profile_depth * scale]} />
              <meshStandardMaterial color="#94A3B8" metalness={0.9} roughness={0.1} />
            </mesh>)}
            </>}
            {pdm.components.map((component) => {
              const id = component.cem_component_id;
              return <ComponentMesh key={component.id} comp={component}
                transform={componentTransform(component, editorTransforms[id])}
                isSelected={selectedId === id} isHovered={hoveredObjectId === id || hoveredObjectId === component.id}
                exploded={explodedView} hidden={editorHiddenComponentIds.includes(id)}
                mode={!commandBusy && canEditEngineering() && !component.placement_locked && selectedId === id && editorMode === 'translate' ? 'translate' : null}
                snapEnabled={editorSnapEnabled} gridMm={editorGridMm}
                onSelect={selectObject} onHover={hoverObject} onTransform={updateEditorTransform} onCommit={commitEditorTransform} />;
            })}
            {wireVisibility && pdm.routes.map((route) => <WireMesh key={route.id} route={route} draft={hasDraftEdits}
              onSelect={selectObject}
              highlighted={selectedObjectId===route.conductor_id||selectedObjectId===route.id||selectedObjectId===route.net_id||selectedObjectId===route.from_component||selectedObjectId===route.to_component||!!selectedDuct&&!!route.duct_ids?.includes(selectedDuct.id)}
              dimmed={!!selectedDuct&&!route.duct_ids?.includes(selectedDuct.id)}/>)}
            </>}
          </Canvas>
          <ViewportCameraControls view="threeD" viewportRef={viewportRef}/>
          </DesignViewport>
          {warnings.length > 0 && <div className="absolute bottom-3 left-3 rounded-lg border border-amber-700 bg-slate-950/90 px-3 py-2 text-xs text-amber-200">
            {warnings.length} placement warning{warnings.length === 1 ? '' : 's'}
          </div>}
        </div>

        {!embedded&&<aside className={`${drawer==='properties'?'block':'hidden xl:block'} absolute right-0 top-0 z-40 h-full w-64 xl:static xl:w-auto min-h-0 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900 p-3`} aria-label="Properties inspector">
          <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-300">Properties inspector</h4>
          {selectedDuct?<div className="space-y-2 text-xs text-slate-300"><p className="font-semibold">{selectedDuct.label}</p><p>{selectedDuct.catalog_id}</p><p>{selectedDuct.width} × {selectedDuct.height} × {selectedDuct.depth} mm</p><p>Estimated fill: {selectedDuct.capacity_pct}% / {selectedDuct.max_fill_pct}% limit</p><p>{selectedDuct.route_ids.length} routed conductors</p><p className="text-slate-500">Trunks follow this trough; terminal leads leave it locally.</p></div>:selectedAccessory?<div className="space-y-2 text-xs text-slate-300"><p className="font-semibold">{selectedAccessory.name}</p><p>{selectedAccessory.catalog_id}</p><p>{selectedAccessory.material}</p><p>{selectedAccessory.width} × {selectedAccessory.height} × {selectedAccessory.depth} mm</p></div>:!selectedComponent || !selectedTransform ? <p className="text-xs text-slate-500">Select a component in the tree or viewport.</p> : <>
            <div className="mb-3 border-b border-slate-800 pb-3">
              <p className="text-sm font-semibold text-slate-100">{selectedComponent.name}</p>
              <p className="font-mono text-[10px] text-blue-300">{selectedComponent.cem_component_id} · {selectedComponent.category}</p>
              <p className="mt-1 text-[10px] text-slate-500">{selectedComponent.width} × {selectedComponent.height} × {selectedComponent.depth} mm</p>
            </div>
            <label className="mb-3 flex items-center gap-2 text-xs text-slate-300">
              <input type="checkbox" checked={!editorHiddenComponentIds.includes(selectedComponent.cem_component_id)}
                onChange={() => toggleComponentVisibility(selectedComponent.cem_component_id)} /> Visible in 3D
            </label>
            <div className="grid grid-cols-2 gap-2">
              {(['x', 'y', 'z'] as const).map((field) => <label key={field} className="text-[10px] text-slate-400">
                Position {field.toUpperCase()} (mm)
                <input aria-label={`Position ${field.toUpperCase()} in millimeters`} type="number" disabled={!canEditEngineering()||!!selectedComponent.placement_locked} value={Number(selectedTransform[field].toFixed(1))}
                  onChange={(event) => {if(event.target.value!=='')updateNumeric(field, Number(event.target.value));}} onBlur={commitEditorTransform}
                  className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-100" />
              </label>)}
              <label className="text-[10px] text-slate-400">Rotation Z (°)
                <input aria-label="Rotation Z in degrees" type="number" disabled value={Number(selectedTransform.rotation_deg.toFixed(1))}
                  className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-100" />
              </label>
            </div>
          </>}
          <div className="mt-4 border-t border-slate-800 pt-3">
            <h5 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-300"><AlertTriangle className="h-3.5 w-3.5 text-amber-400" />Collision & clearance</h5>
            {warnings.length === 0 ? <p className="text-[10px] text-emerald-300">No draft placement warnings.</p> : <ul className="space-y-1.5">
              {warnings.slice(0, 12).map((warning) => <li key={warning.id} className={`text-[10px] ${warning.type === 'COLLISION' || warning.type === 'BOUNDARY' ? 'text-red-300' : 'text-amber-300'}`}>
                <span className="font-semibold">{warning.type}:</span> {warning.message}
              </li>)}
              {warnings.length > 12 && <li className="text-[10px] text-slate-500">and {warnings.length - 12} more</li>}
            </ul>}
            <p className="mt-2 text-[9px] leading-relaxed text-slate-500">Prototype footprint checks use rotated 2D bounding boxes. They do not replace backend physical validation.</p>
          </div>
        </aside>}
      </div>
    </div>
  );
};
