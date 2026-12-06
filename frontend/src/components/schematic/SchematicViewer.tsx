import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background, BaseEdge, ConnectionMode, EdgeLabelRenderer, getSmoothStepPath,
  Handle, MiniMap, Position, ReactFlow, ReactFlowProvider, useEdgesState, useNodesState, useReactFlow, useUpdateNodeInternals,
  type Connection, type EdgeProps, type NodeProps, type NodeTypes, type EdgeTypes,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { DesignViewport, type DesignViewportHandle } from '../common/DesignViewport';
import {useWorkspaceStore} from '../../stores/workspaceStore';
import { GitBranch, Plus, TriangleAlert, X } from 'lucide-react';
import { useProjectStore } from '../../stores/projectStore';
import {engineeringId} from '../../stores/selectionStore';
import {useCommandStore} from '../../stores/commandStore';
import {canEditEngineering, proposeOperation} from '../../stores/operationActions';
import {OperationPreview} from '../workspace/OperationPreview';
import {ConnectionPreview, type ConnectionDraft} from './ConnectionPreview';
import { buildSchematicGraph, validateSchematicGraph, type SchematicEdge, type SchematicGraphData,
  type SchematicNode, type SchematicEdgeData, type WireClass } from './schematicGraph';

const SymbolNode: React.FC<NodeProps<SchematicNode>> = ({ id, data, selected }) => {
  const updateNodeInternals = useUpdateNodeInternals();
  // Receipts replace graph nodes without necessarily changing DOM dimensions.
  // ResizeObserver need not fire; refresh handle bounds for the saved pin layout.
  useEffect(() => {updateNodeInternals(id);}, [id, data.terminals, data.width, data.height, updateNodeInternals]);
  const top = data.terminals.filter((terminal) => terminal.y <= data.height / 2);
  const bottom = data.terminals.filter((terminal) => terminal.y > data.height / 2);
  const handles = (terminals: typeof data.terminals, position: Position, kind: 'source' | 'target') =>
    terminals.map((terminal) => {
      const xPct = data.width ? (terminal.x / data.width) * 100 : 50;
      const yPct = data.height ? (terminal.y / data.height) * 100 : 50;
      const vertical = position === Position.Top || position === Position.Bottom;
      return <Handle key={`${kind}:${terminal.id}`} id={`${kind}:${terminal.id}`} type={kind} position={position}
        title={`${terminal.id} ${kind}`} style={vertical ? { left: `${xPct}%` } : { top: `${yPct}%` }} />;
    });
  const lines = data.label.split('\n');
  return <div className={`relative flex h-full w-full flex-col items-center justify-center rounded-md border bg-slate-900 px-2 text-center shadow-lg ${selected ? 'border-blue-400 ring-2 ring-blue-500/40' : 'border-slate-600'}`}
    style={{ width:data.width, height:data.height }}>
    {handles(top, Position.Top, 'target')}{handles(top, Position.Top, 'source')}
    {handles(bottom, Position.Bottom, 'target')}{handles(bottom, Position.Bottom, 'source')}
    <span className="text-[11px] font-bold text-slate-100">{lines[0]}</span>
    {lines[1] && <span className="text-[9px] text-slate-400">{lines[1]}</span>}
    <span className="mt-1 text-[8px] uppercase tracking-wide text-slate-500">{data.symbolType}</span>
  </div>;
};

const JunctionNode: React.FC<NodeProps<SchematicNode>> = ({ data, selected }) => <div className="relative flex h-4 w-4 items-center justify-center rounded-full border border-amber-300 bg-amber-400 shadow-[0_0_10px_#fbbf24]"
  title={`Junction · ${data.netId || data.label}`}>
  <Handle id="target:net" type="target" position={Position.Top} />
  <Handle id="source:net" type="source" position={Position.Bottom} />
  {selected && <span className="absolute left-5 whitespace-nowrap text-[10px] text-amber-200">{data.label}</span>}
</div>;

const WireEdge: React.FC<EdgeProps<SchematicEdge>> = ({ id, sourceX, sourceY, targetX, targetY, sourcePosition,
  targetPosition, data, selected }) => {
  const [draftPath, labelX, labelY] = getSmoothStepPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, borderRadius:0 });
  const path = data?.svg_path || draftPath;
  return <>
    <BaseEdge id={id} path={path} style={{ stroke: selected ? '#F8FAFC' : data?.color || '#64748B', strokeWidth: selected ? 3 : 2 }} />
    {data?.crossings?.map((p,i)=><g key={'cross-'+i} pointerEvents="none"><circle cx={p.x} cy={p.y} r={5} fill="#020617"/><path d={p.axis==='VERTICAL'?`M ${p.x} ${p.y-5} V ${p.y+5}`:`M ${p.x-5} ${p.y} H ${p.x+5}`} stroke={data.color} strokeWidth={2}/></g>)}
    {data?.junctions?.map((p,i)=><circle key={'junction-'+i} cx={p.x} cy={p.y} r={3} fill={data.color} pointerEvents="none"/>)}
    <EdgeLabelRenderer><div className="nodrag nopan absolute rounded bg-slate-950/90 px-1.5 py-0.5 font-mono text-[9px] text-slate-200"
      style={{ transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`, pointerEvents: 'all' }}>
      {selected ? data?.net_name || 'Unlabelled' : ''} <span className="text-slate-500">{selected ? data?.wire_class || '' : ''}</span>
    </div></EdgeLabelRenderer>
  </>;
};

const nodeTypes: NodeTypes = { symbol: SymbolNode as React.ComponentType<NodeProps>, junction: JunctionNode as React.ComponentType<NodeProps> };
const edgeTypes = { wire: WireEdge } as unknown as EdgeTypes;
const wireClasses: WireClass[] = ['POWER', 'CONTROL', 'SIGNAL', 'NEUTRAL', 'PE'];
const colors: Record<WireClass, string> = { POWER: '#EF4444', CONTROL: '#A78BFA', SIGNAL: '#F59E0B', NEUTRAL: '#3B82F6', PE: '#22C55E' };

const SchematicCanvas: React.FC<{ data: SchematicGraphData;embedded?:boolean }> = ({ data,embedded=false }) => {
  const { selectObject, selectedObjectId, projectId } = useProjectStore();
  const command=useCommandStore();
  const readOnly=!canEditEngineering();
  const viewportRef=useRef<DesignViewportHandle>(null);
  const canvasHost=useRef<HTMLDivElement>(null);
  const flow=useReactFlow<SchematicNode,SchematicEdge>();
  const [zoomPercent,setZoomPercent]=useState(100);
  const [showProperties,setShowProperties]=useState(false);
  const fit=()=>void flow.fitView({padding:0.15,minZoom:0.02,maxZoom:1,duration:150});
  useEffect(()=>useWorkspaceStore.subscribe((state,previous)=>{
    const command=state.cameraCommand;
    if(command===previous.cameraCommand||useProjectStore.getState().activeTab!=='schematic'||!command)return;
    if(command.action==='fit')fit();
    if(command.action==='fullscreen')void viewportRef.current?.enterFullscreen();
  }),[]);
  useEffect(()=>{
    if(!canvasHost.current||typeof ResizeObserver==='undefined')return;
    let frame=0;
    const observer=new ResizeObserver(()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(fit);});
    observer.observe(canvasHost.current);
    return()=>{observer.disconnect();cancelAnimationFrame(frame);};
  },[]);
  const initial = useMemo(() => buildSchematicGraph(data), [data]);
  const [nodes, setNodes, onNodesChange] = useNodesState<SchematicNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<SchematicEdge>(initial.edges);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [wireFilter, setWireFilter] = useState<'ALL' | WireClass>('ALL');
  const [connectionDraft,setConnectionDraft]=useState<ConnectionDraft|null>(null);

  useEffect(() => {
    const graph = buildSchematicGraph(data);
    setNodes(graph.nodes);
    setEdges(graph.edges);
    setSelectedEdgeId(null);
  }, [data, setNodes, setEdges]);

  const violations = useMemo(() => validateSchematicGraph(nodes, edges), [nodes, edges]);
  const matchesSelection = (id: string) => engineeringId(id, useProjectStore.getState()) === selectedObjectId;
  const selectedNode = nodes.find((node) => matchesSelection(node.id)) || null;
  const selectedEdge = edges.find((edge) => edge.id === selectedEdgeId) || null;
  const selectedNet=edges.find(e=>e.id===selectedObjectId||e.data?.net_id===selectedObjectId)?.data?.net_id;
  const visibleEdges = edges.filter((edge) => wireFilter === 'ALL' || edge.data?.wire_class === wireFilter).map(edge=>({...edge,selected:matchesSelection(edge.id)||!!selectedNet&&edge.data?.net_id===selectedNet}));

  const onConnect = useCallback((connection: Connection) => {
    if(!canEditEngineering())return;
    if (!connection.source || !connection.target || !connection.sourceHandle || !connection.targetHandle) return;
    setConnectionDraft({action:'CREATE',connectionId:null,sourcePin:connection.sourceHandle.replace(/^(source|target):/,''),
      targetPin:connection.targetHandle.replace(/^(source|target):/,'')});
  }, []);

  const addJunction = () => {
    if(!canEditEngineering())return;
    const s=useProjectStore.getState(),page=s.document?.snapshots.schematic;
    const pin=page?.symbols.find(s=>s.id===selectedNode?.id)?.pins.find(p=>
      (page.wires.filter(w=>w.source_pin_id===p.id||w.target_pin_id===p.id).length)>=2);
    if(!pin){s.setError('Select a symbol with a shared CEM pin to show a junction. Crossings do not create connectivity.');return;}
    if(proposeOperation({type:'UpdateJunctionPresentation',target:{pin_id:pin.id},parameters:{visible:true,label:pin.label}},['schematic']))
      void useCommandStore.getState().commitProposal();
  };

  const updateSelectedEdge = (patch: Partial<SchematicEdgeData>) => {
    if (!selectedEdgeId||patch.net_name===undefined)return;
    if(proposeOperation({type:'UpdateSchematicLabel',target:{kind:'wire',id:selectedEdgeId},parameters:{label:patch.net_name}},['schematic']))
      void useCommandStore.getState().commitProposal();
  };

  return <div className={embedded?"workspace-viewer":"flex min-h-0 flex-1 flex-col gap-3"}>
    <OperationPreview/>
    {connectionDraft&&useProjectStore.getState().document?.snapshots.schematic&&<ConnectionPreview key={JSON.stringify(connectionDraft)} initial={connectionDraft} onClose={()=>setConnectionDraft(null)}/>}
    <div data-viewer-chrome className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900 p-3">
      <div className="flex items-center gap-3"><div className="rounded-xl bg-blue-500/10 p-2 text-blue-400"><GitBranch className="h-5 w-5" /></div>
        <div><h3 className="text-sm font-bold text-slate-200">Interactive Electrical Schematic</h3>
          <p className="text-xs text-slate-400">Shared operations · page presentation separate from CEM connectivity</p></div></div>
      <div className="flex flex-wrap items-center gap-2 text-xs"><button type="button" aria-label="Open schematic fullscreen" onClick={()=>void viewportRef.current?.enterFullscreen()} className="editor-tool">Fullscreen</button>
        <button type="button" onClick={()=>setShowProperties(v=>!v)} aria-pressed={showProperties} className="editor-tool lg:hidden">Properties</button>
        <select aria-label="Filter wire class" value={wireFilter} onChange={(event) => setWireFilter(event.target.value as 'ALL' | WireClass)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-2 text-slate-200">
          <option value="ALL">All wires</option>{wireClasses.map((wireClass) => <option key={wireClass} value={wireClass}>{wireClass}</option>)}
        </select>
        <button type="button" disabled={readOnly} onClick={()=>setConnectionDraft({action:'CREATE',connectionId:null})} className="editor-tool">Connect terminals</button>
        <button type="button" disabled={readOnly} onClick={addJunction} className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-slate-200 hover:bg-slate-800"><Plus className="h-3.5 w-3.5" /> Junction</button>
      </div>
    </div>

    <div className="viewer-grid relative grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(0,1fr)_260px]">
      <div ref={canvasHost} className="viewer-canvas relative min-h-0 overflow-hidden rounded-2xl border border-slate-800 bg-slate-950">
        <DesignViewport controlRef={viewportRef} name="schematic" onExpandedChange={()=>requestAnimationFrame(fit)}>
        <div className="absolute left-3 top-3 z-10 rounded-lg border border-amber-500/30 bg-slate-950/90 px-2.5 py-1.5 text-[10px] text-amber-200">Symbol moves change page presentation · Pin connections require electrical preview</div>
        {embedded&&<div className="camera-controls" role="toolbar" aria-label="Schematic tools">
          <select aria-label="Filter schematic wire class" value={wireFilter} onChange={e=>setWireFilter(e.target.value as 'ALL'|WireClass)}><option value="ALL">All wires</option>{wireClasses.map(value=><option key={value} value={value}>{value}</option>)}</select>
          <button onClick={addJunction}>Add junction</button>
        </div>}
        <ReactFlow connectionMode={ConnectionMode.Loose} nodes={nodes.map(n=>({...n,draggable:!readOnly,selected:matchesSelection(n.id)}))} edges={visibleEdges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
          onNodesChange={changes=>onNodesChange(changes.filter(c=>c.type==='select'||c.type==='dimensions'||(!readOnly&&c.type==='position')))} onEdgesChange={changes=>onEdgesChange(changes.filter(c=>c.type==='select'))} onConnect={onConnect}
          onNodeDragStart={(_,node)=>setEdges(edges=>edges.map(e=>e.source===node.id||e.target===node.id?{...e,data:{...e.data!,svg_path:undefined}}:e))}
          onNodeDragStop={(_,node)=>{
            const before=data.symbols.find(s=>s.id===node.id);
            if(!before||(before.x===node.position.x&&before.y===node.position.y))return;
            if(proposeOperation({type:'MoveSymbol',target:{symbol_id:node.id},parameters:{position_mm:node.position}},['schematic']))
              void useCommandStore.getState().commitProposal().then(()=>{
                const s=useProjectStore.getState();if(s.projectId!==projectId||!s.schematicData)return;
                const graph=buildSchematicGraph(s.schematicData);setNodes(graph.nodes);setEdges(graph.edges);
              });
          }}
          onNodeClick={(_, node) => { selectObject(node.id); setSelectedEdgeId(null); }}
          onEdgeClick={(_, edge) => {setSelectedEdgeId(edge.id);selectObject(edge.id);}}
          onPaneClick={() => { setSelectedEdgeId(null); selectObject(null); }}
          onSelectionChange={({ nodes: chosenNodes, edges: chosenEdges }) => {
            if (chosenNodes[0]) selectObject(chosenNodes[0].id);
            setSelectedEdgeId(chosenEdges[0]?.id || null);
          }}
          onMove={(_,viewport)=>setZoomPercent(Math.round(viewport.zoom*100))}
          fitView fitViewOptions={{ padding: 0.15, minZoom:0.02, maxZoom:1 }} minZoom={0.02} maxZoom={8} zoomOnScroll zoomOnPinch zoomOnDoubleClick preventScrolling nodesConnectable={!readOnly} nodesDraggable={!readOnly}
          selectionOnDrag={false} panOnDrag deleteKeyCode={null}>
          <Background color="#334155" gap={24} size={1} /><MiniMap nodeColor={(node) => node.type === 'junction' ? '#FBBF24' : '#334155'} />

        </ReactFlow>
        <div role="toolbar" aria-label="Schematic zoom controls" className="absolute bottom-3 left-3 z-20 flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/95 p-1 text-xs">
        <button type="button" aria-label="Zoom in schematic" onClick={()=>void flow.zoomIn({duration:150})} className="editor-tool">+</button>
        <output aria-label="Schematic zoom" className="w-12 text-center font-mono">{zoomPercent}%</output>
        <button type="button" aria-label="Zoom out schematic" onClick={()=>void flow.zoomOut({duration:150})} className="editor-tool">−</button>
        <button type="button" aria-label="Fit schematic" onClick={fit} className="editor-tool">Fit</button>
        </div>
        </DesignViewport>
      </div>

      {!embedded&&<aside className={`${showProperties?'flex':'hidden lg:flex'} absolute right-0 top-0 z-40 h-full w-64 overflow-auto lg:static lg:w-auto min-h-0 flex-col gap-3 rounded-2xl border border-slate-800 bg-slate-900 p-4`}>
        <div className="flex items-center justify-between"><h4 className="text-sm font-semibold text-slate-100">Electrical properties</h4>
          {selectedEdge && <button disabled={readOnly} aria-label="Delete selected wire" onClick={() => setConnectionDraft({action:'DELETE',connectionId:selectedEdge.data!.conductor_id!})} className="text-slate-400 hover:text-red-300"><X className="h-4 w-4" /></button>}</div>
        {selectedEdge ? <>
          <div className="text-[10px] font-mono text-slate-500">{selectedEdge.id}</div>
          <button disabled={readOnly} onClick={()=>setConnectionDraft({action:'REPLACE',connectionId:selectedEdge.data!.conductor_id!})} className="editor-tool">Edit connection</button>
          <label className="text-xs text-slate-400">Net ID<input aria-label="Net ID" value={selectedEdge.data?.net_id || ''} readOnly
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 font-mono text-sm text-slate-100" /></label>
          <label className="text-xs text-slate-400">Wire label<input key={selectedEdge.id+selectedEdge.data?.net_name} disabled={readOnly} aria-label="Wire label" defaultValue={selectedEdge.data?.net_name || ''} onBlur={(event) => {if(event.target.value!==selectedEdge.data?.net_name)updateSelectedEdge({ net_name: event.target.value });}}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-slate-100" /></label>
          <label className="text-xs text-slate-400">Electrical class<select disabled aria-label="Electrical class" value={selectedEdge.data?.wire_class || 'POWER'}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-slate-100">{wireClasses.map((item) => <option key={item}>{item}</option>)}</select></label>
          <p className="break-all text-[10px] text-slate-500">{selectedEdge.source} ({selectedEdge.sourceHandle}) → {selectedEdge.target} ({selectedEdge.targetHandle})</p>
        </> : selectedNode ? <>
          <div className="text-[10px] font-mono text-slate-500">Stable object ID · {selectedNode.id}</div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3"><div className="text-sm font-semibold text-slate-100">{selectedNode.data.name}</div>
            <div className="mt-1 text-xs text-slate-400">{selectedNode.data.category} / {selectedNode.data.symbolType}</div></div>
          <div className="text-xs font-semibold text-slate-300">Terminals</div>
          <div className="max-h-40 space-y-1 overflow-auto">{selectedNode.data.terminals.map((terminal) => <div key={terminal.id} className="flex justify-between rounded bg-slate-950 px-2 py-1.5 text-[10px] font-mono text-slate-400"><span>{terminal.id}</span><span>{terminal.x}, {terminal.y}</span></div>)}
            {!selectedNode.data.terminals.length && <div className="text-xs text-slate-500">Junction node</div>}</div>
          <div className="text-[10px] text-slate-500">CEM electrical properties are read-only in this schematic draft.</div>
        </> : <p className="text-xs leading-5 text-slate-400">Select a component or wire to inspect stable IDs, terminals, net labels, and electrical class.</p>}

        <div className="mt-auto border-t border-slate-800 pt-3"><div className="mb-2 flex items-center gap-2 text-xs font-semibold text-slate-300"><TriangleAlert className="h-3.5 w-3.5 text-amber-400" />Draft rule checks <span className="ml-auto font-mono text-slate-500">{violations.length}</span></div>
          <div className="max-h-36 space-y-1 overflow-auto">{data.validation_results?.slice(0,4).map(v=><p key={v.id} className="text-amber-300">{v.message}</p>)}{violations.length ? violations.slice(0, 8).map((violation, index) => <div key={`${violation.objectId}-${violation.code}-${index}`} className={`rounded px-2 py-1.5 text-[10px] ${violation.severity === 'ERROR' ? 'bg-red-950/60 text-red-200' : 'bg-amber-950/50 text-amber-200'}`}>{violation.message}</div>) : <div className="text-[10px] text-emerald-300">No draft graph rule issues found.</div>}</div>
        </div>
      </aside>}
    </div>
  </div>;
};

export const SchematicViewer: React.FC<{embedded?:boolean}> = ({embedded=false}) => {
  const schematicData = useProjectStore((state) => state.schematicData) as SchematicGraphData | null;
  if (!schematicData) return <div className="p-12 text-center text-slate-500 font-mono text-sm">No schematic data loaded. Click "Generate Design" to build the schematic diagram.</div>;
  return <div className={embedded?"workspace-viewer":"flex h-full min-h-0 flex-col overflow-hidden bg-slate-950 p-4 md:p-6"}><ReactFlowProvider><SchematicCanvas embedded={embedded} data={schematicData} /></ReactFlowProvider></div>;
};
