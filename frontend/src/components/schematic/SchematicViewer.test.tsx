import React,{act} from 'react';
import {createRoot,Root} from 'react-dom/client';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {useProjectStore} from '../../stores/projectStore';
const flow=vi.hoisted(()=>({zoomIn:vi.fn(),zoomOut:vi.fn(),fitView:vi.fn(),updateNodeInternals:vi.fn()}));
vi.mock('@xyflow/react',()=>({
 ReactFlowProvider:({children}:any)=><>{children}</>,ReactFlow:({children,nodes,nodeTypes}:any)=><div>{nodes.map((node:any)=>{const Node=nodeTypes[node.type];return <Node key={node.id} {...node}/>;})}{children}</div>,
 useUpdateNodeInternals:()=>flow.updateNodeInternals,
 useReactFlow:()=>flow,useNodesState:(initial:any)=>[initial,vi.fn(),vi.fn()],useEdgesState:(initial:any)=>[initial,vi.fn(),vi.fn()],
 Background:()=>null,MiniMap:()=>null,BaseEdge:()=>null,EdgeLabelRenderer:({children}:any)=><>{children}</>,Handle:()=>null,
 Position:{Top:'top',Bottom:'bottom'},ConnectionMode:{Loose:'loose'},getSmoothStepPath:()=>['M 0 0 L 10 10',0,0],
}));
import {SchematicViewer} from './SchematicViewer';
(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement('div');document.body.append(host);root=createRoot(host);useProjectStore.setState({schematicData:{width:1200,height:700,symbols:[],wires:[]}});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();});

it('refreshes handles after a same-size saved graph replacement',()=>{
 const symbol={id:'symbol-1',name:'Device',type:'MCB',category:'MCB',x:20,y:20,width:40,height:80,label:'Device',
  terminals:[{id:'pin-1',x:40,y:20}]};
 useProjectStore.setState({schematicData:{width:300,height:400,symbols:[symbol],wires:[]}});
 act(()=>root.render(<SchematicViewer/>));
 expect(flow.updateNodeInternals).toHaveBeenCalledWith('symbol-1');
 flow.updateNodeInternals.mockClear();
 act(()=>useProjectStore.setState({schematicData:{width:300,height:400,
  symbols:[{...symbol,terminals:[{id:'pin-1',x:50,y:20}]}],wires:[]}}));
 expect(flow.updateNodeInternals).toHaveBeenCalledWith('symbol-1');
});

it('keeps zoom and fit controls inside the canvas so they remain available in fullscreen',async()=>{
 act(()=>root.render(<SchematicViewer/>));
 const pane=host.querySelector('[aria-label="schematic canvas"]')!;
 const click=(label:string)=>act(()=>(pane.querySelector(`[aria-label="${label}"]`) as HTMLButtonElement).click());
 click('Zoom in schematic');expect(flow.zoomIn).toHaveBeenCalled();
 click('Zoom out schematic');expect(flow.zoomOut).toHaveBeenCalled();
 click('Fit schematic');expect(flow.fitView).toHaveBeenCalledWith(expect.objectContaining({minZoom:0.02}));
 await act(async()=>{(pane.querySelector('[aria-label="Fullscreen schematic"]') as HTMLButtonElement).click();});
 expect(pane.getAttribute('data-expanded')).toBe('true');
 expect(pane.querySelector('[aria-label="Zoom in schematic"]')).not.toBeNull();
});

it('observes the canvas container and refits after workspace panel resizing',()=>{
 let resized!:ResizeObserverCallback;
 const observe=vi.fn(),disconnect=vi.fn();
 vi.stubGlobal('ResizeObserver',class{constructor(callback:ResizeObserverCallback){resized=callback;}observe=observe;disconnect=disconnect;});
 vi.stubGlobal('requestAnimationFrame',(callback:FrameRequestCallback)=>{callback(0);return 1;});
 vi.stubGlobal('cancelAnimationFrame',vi.fn());
 act(()=>root.render(<SchematicViewer embedded/>));
 expect(observe).toHaveBeenCalledOnce();
 expect(host.querySelector('aside')).toBeNull();
 act(()=>resized([],{} as ResizeObserver));
 expect(flow.fitView).toHaveBeenCalled();
 act(()=>root.render(<div/>));
 expect(disconnect).toHaveBeenCalledOnce();
 vi.unstubAllGlobals();
});
