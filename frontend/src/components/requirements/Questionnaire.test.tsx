import React,{act} from 'react';
import {createRoot,Root} from 'react-dom/client';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {Questionnaire} from './Questionnaire';
import {useProjectStore} from '../../stores/projectStore';
import {useJobStore} from '../../stores/jobStore';
import {useWorkspaceCommands} from '../workspace/useWorkspaceCommands';
import {documentSchematicGraph} from '../schematic/schematicGraph';
import type {DocumentView} from '../../types/document';
import fixture from '../../types/fixtures/document-v1.json';
import {authorizeTestSession} from '../../api/testLocalSession';
(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
function Requirements() {
  const commands = useWorkspaceCommands(() => {});
  return <Questionnaire generation={commands.recompute} save={commands.save}/>;
}
beforeEach(async()=>{await authorizeTestSession();host=document.createElement('div');document.body.append(host);root=createRoot(host);useProjectStore.setState({document:null,viewedRevisionId:null,pendingRecovery:null,validationErrors:[],validationWarnings:[],projectId:'P1',archetypes:[],isGenerating:false,isSaving:false,isLoadingProject:false,errorMessage:null,requirementValues:{},projectConfiguration:{},hasUnsavedChanges:false,pendingEditorEdit:null,editorTransforms:{},pdm:null,cem:null,schematicData:null});useJobStore.setState({jobs:{},pending:{},tracking:{}});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.restoreAllMocks();vi.unstubAllGlobals();});

it('renders server ranges and evaluates conditional questions against server defaults',async()=>{
  const questions=[{id:'phases',label:'Supply phases',type:'number',default:3,required:true,validation:{min:1,max:3},depends_on:[]},
    {id:'neutral_required',label:'Neutral bar',type:'boolean',default:true,required:true,validation:{},depends_on:[{field:'phases',operator:'equals',value:3}]}];
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>new Response(JSON.stringify(url.includes('/enclosures')?[]:questions))));
  await act(async()=>{root.render(<Requirements/>);await new Promise(r=>setTimeout(r,0));});
  expect(host.textContent).toContain('Neutral bar');
  expect(host.querySelector('[aria-label="Supply phases"]')?.getAttribute('max')).toBe('3');
});

it('starts an incomplete load draft and preserves feeder IDs after rename',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Requirements/>);await new Promise(r=>setTimeout(r,0));});
  act(()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Start per-feeder load schedule')!.click());
  act(()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Add feeder')!.click());
  const before=structuredClone(useProjectStore.getState().requirementValues.load_schedule);
  expect(before.feeders[0].loads[0].connected_current.value).toBeNull();
  const input=host.querySelector('[aria-label="Feeder 1 name"]') as HTMLInputElement;
  act(()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')!.set!.call(input,'Kitchen');input.dispatchEvent(new Event('input',{bubbles:true}));});
  const after=useProjectStore.getState().requirementValues.load_schedule;
  expect(after.feeders[0].name).toBe('Kitchen');
  expect(after.feeders[0].id).toBe(before.feeders[0].id);
  expect(after.feeders[0].loads).toEqual(before.feeders[0].loads);
  const current=host.querySelector('[aria-label="Kitchen / Load connected_current"]') as HTMLInputElement;
  const setCurrent=(v:string)=>act(()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')!.set!.call(current,v);current.dispatchEvent(new Event('input',{bubbles:true}));});
  setCurrent('12');
  const entered=useProjectStore.getState().requirementValues.load_schedule;
  expect(entered.feeders[0].loads[0].connected_current).toMatchObject({value:12,unit:'A',state:'CONFIRMED'});
  expect(entered.evidence[0].kind).toBe('USER');
  setCurrent('');
  const cleared=useProjectStore.getState().requirementValues.load_schedule;
  expect(cleared.feeders[0].loads[0].id).toBe(before.feeders[0].loads[0].id);
  expect(cleared.feeders[0].loads[0].connected_current).toMatchObject({value:null,state:'MISSING'});
});

it('uses supported numeric options and applies suggestions only when the user asks',async()=>{
  const questions=[
    {id:'num_feeders',label:'Number of Feeders',type:'number',default:12,options:[4,8,12,16],required:true,validation:{min:4,max:16},depends_on:[]},
    {id:'phases',label:'Phases',type:'number',default:3,options:[3],required:true,validation:{},depends_on:[]},
    {id:'spare_capacity_pct',label:'Spare',type:'number',default:20,options:[0,20,50],required:true,validation:{},depends_on:[]},
    {id:'incomer_rating',label:'Incomer Current Rating',type:'number',default:250,options:[100,250],unit:'A',required:true,validation:{},depends_on:[]}];
  useProjectStore.setState({requirementValues:{num_feeders:12,incomer_rating:250}});
  vi.stubGlobal('fetch',vi.fn(async(url:string,init?:RequestInit)=>{
    if(url.endsWith('/suggestions')){
      const values=JSON.parse(String(init?.body));return new Response(JSON.stringify({suggestions:{incomer_rating:{value:values.num_feeders===4?100:250,reason:'Estimated demand'}},estimates:{},assumptions:[]}));
    }
    return new Response(JSON.stringify(url.includes('/enclosures')?[]:questions));
  }));
  await act(async()=>{root.render(<Requirements/>);await new Promise(r=>setTimeout(r,0));});
  const rating=host.querySelector('[aria-label="Incomer Current Rating"]') as HTMLSelectElement;
  expect(rating.tagName).toBe('SELECT');expect(Array.from(rating.options,o=>o.value)).toEqual(['100','250']);
  expect(host.querySelector('input[aria-label="Incomer Current Rating"]')).toBeNull();
  const feeders=host.querySelector('[aria-label="Number of Feeders"]') as HTMLSelectElement;
  await act(async()=>{feeders.value='4';feeders.dispatchEvent(new Event('change',{bubbles:true}));});
  await act(async()=>{await new Promise(r=>setTimeout(r,260));});
  expect(useProjectStore.getState().requirementValues.incomer_rating).toBe(250);
  act(()=>(host.querySelector('[aria-label="Use suggested Incomer Current Rating"]') as HTMLButtonElement).click());
  expect(useProjectStore.getState().requirementValues.incomer_rating).toBe(100);
  act(()=>{rating.value='250';rating.dispatchEvent(new Event('change',{bubbles:true}));});
  expect(useProjectStore.getState().requirementValues.incomer_rating).toBe(250);
});


it('starts draft generation and shows a busy indicator while preventing another submission', async()=>{
  const view = structuredClone(fixture) as unknown as DocumentView;
  useProjectStore.setState({document:view,schematicData:documentSchematicGraph(view)});
  const submit=vi.spyOn(useJobStore.getState(),'submit').mockImplementation(async()=>{
    useJobStore.setState({pending:{P1:true}});
  });
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Requirements/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Generate panel design')!;
  act(()=>button.click());
  act(()=>button.click());
  expect(submit).toHaveBeenCalledOnce();
  expect(button.getAttribute('aria-busy')).toBe('true');
  expect(button.querySelector('.bolt-loader--animated')).not.toBeNull();
  expect(button.disabled).toBe(true);
  act(()=>useJobStore.setState({pending:{}}));
  expect(button.querySelector('.bolt-loader')).toBeNull();
  expect(button.disabled).toBe(false);
});

it('offers draft save and protects unsaved requirements from generation',async()=>{
  const view = structuredClone(fixture) as unknown as DocumentView;
  useProjectStore.setState({document:view,schematicData:documentSchematicGraph(view),hasUnsavedChanges:true});
  const save=vi.spyOn(useProjectStore.getState(),'saveCurrentProject').mockImplementation(async()=>{
    useProjectStore.setState({hasUnsavedChanges:false});
  });
  const submit=vi.spyOn(useJobStore.getState(),'submit').mockResolvedValue();
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Requirements/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const buttons=Array.from(host.querySelectorAll('button'));
  const button=buttons.find(b=>b.textContent==='Generate panel design')!;
  expect(button.disabled).toBe(true);
  expect(host.textContent).toContain('Save input drafts');
  act(()=>button.click());
  expect(submit).not.toHaveBeenCalled();
  act(()=>buttons.find(b=>b.textContent==='Save draft')!.click());
  expect(save).toHaveBeenCalledOnce();
  expect(button.disabled).toBe(false);
});

it('offers recompute while preserving the guard against automatic field publication',async()=>{
  const view = structuredClone(fixture) as unknown as DocumentView;
  useProjectStore.setState({document:view,cem:fixture.snapshots.cem as any,pdm:fixture.snapshots.pdm as any,
    schematicData:documentSchematicGraph(view)});
  const change=vi.spyOn(useProjectStore.getState(),'applyChangePropagation').mockResolvedValue();
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>new Response(JSON.stringify(url.includes('/enclosures')?[]:[{
    id:'incomer_rating',label:'Rating',type:'number',default:250,required:true,validation:{},depends_on:[],
  }]))));
  await act(async()=>{root.render(<Requirements/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const generation=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Recompute panel design')!;
  expect(generation.disabled).toBe(false);
  expect(host.textContent).toContain('Review and apply the generated design');
  const field=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Automatic change unavailable')!;
  expect(field.disabled).toBe(true);
  act(()=>field.click());
  expect(change).not.toHaveBeenCalled();
});
