import React,{act} from 'react';
import {createRoot,Root} from 'react-dom/client';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {Questionnaire} from './Questionnaire';
import {useProjectStore} from '../../stores/projectStore';
import fixture from '../../types/fixtures/document-v1.json';
import {authorizeTestSession} from '../../api/testLocalSession';
(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const initialActions={validateCurrentRequirements:useProjectStore.getState().validateCurrentRequirements,runDesignPipeline:useProjectStore.getState().runDesignPipeline};
beforeEach(async()=>{await authorizeTestSession();host=document.createElement('div');document.body.append(host);root=createRoot(host);useProjectStore.setState({...initialActions,document:null,viewedRevisionId:null,pendingRecovery:null,validationErrors:[],validationWarnings:[],projectId:'P1',archetypes:[],isGenerating:false,isSaving:false,isLoadingProject:false,errorMessage:null,requirementValues:{},projectConfiguration:{}});});
afterEach(()=>{act(()=>root.unmount());host.remove();useProjectStore.setState(initialActions);vi.unstubAllGlobals();});

it('renders server ranges and evaluates conditional questions against server defaults',async()=>{
  const questions=[{id:'phases',label:'Supply phases',type:'number',default:3,required:true,validation:{min:1,max:3},depends_on:[]},
    {id:'neutral_required',label:'Neutral bar',type:'boolean',default:true,required:true,validation:{},depends_on:[{field:'phases',operator:'equals',value:3}]}];
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>new Response(JSON.stringify(url.includes('/enclosures')?[]:questions))));
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(r=>setTimeout(r,0));});
  expect(host.textContent).toContain('Neutral bar');
  expect(host.querySelector('[aria-label="Supply phases"]')?.getAttribute('max')).toBe('3');
});

it('starts an incomplete load draft and preserves feeder IDs after rename',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(r=>setTimeout(r,0));});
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
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(r=>setTimeout(r,0));});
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


it('shows the jagged bolt throughout validation and generation and blocks duplicate submissions', async()=>{
  let validate!:(valid:boolean)=>void, finish!:()=>void;
  const validation=vi.fn(()=>new Promise<boolean>(resolve=>{validate=resolve;}));
  const generation=vi.fn(()=>new Promise<void>(resolve=>{finish=resolve;}));
  useProjectStore.setState({validateCurrentRequirements:validation,runDesignPipeline:generation});
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.includes('Validate, generate & publish'))!;
  act(()=>{button.click();button.click();});
  expect(validation).toHaveBeenCalledOnce();
  expect(button.textContent).toContain('Validating requirements');
  expect(button.getAttribute('aria-busy')).toBe('true');
  expect(button.querySelector('.bolt-loader--animated')).not.toBeNull();
  expect(button.disabled).toBe(true);
  await act(async()=>validate(true));
  expect(generation).toHaveBeenCalledOnce();
  expect(button.textContent).toContain('Generating & publishing');
  expect(button.querySelector('.bolt-loader--animated')).not.toBeNull();
  await act(async()=>finish());
  expect(button.textContent).toContain('Validate, generate & publish');
  expect(button.querySelector('.bolt-loader')).toBeNull();
  expect(button.disabled).toBe(false);
});

it('stops the loading icon when requirements are invalid and skips generation',async()=>{
  const generation=vi.fn(async()=>{});
  useProjectStore.setState({validateCurrentRequirements:vi.fn(async()=>false),runDesignPipeline:generation});
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify([]))));
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.includes('Validate, generate & publish'))!;
  await act(async()=>button.click());
  expect(generation).not.toHaveBeenCalled();
  expect(button.disabled).toBe(false);
  expect(button.querySelector('.bolt-loader')).toBeNull();
});

it('explains unavailable publication and automatic field changes on an edited working document',async()=>{
  const generation=vi.fn(async()=>{});
  useProjectStore.setState({document:structuredClone(fixture) as any,cem:fixture.snapshots.cem as any,
    runDesignPipeline:generation,hasUnsavedChanges:false});
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>new Response(JSON.stringify(url.includes('/enclosures')?[]:[{
    id:'incomer_rating',label:'Rating',type:'number',default:250,required:true,validation:{},depends_on:[],
  }]))));
  await act(async()=>{root.render(<Questionnaire/>);await new Promise(resolve=>setTimeout(resolve,0));});
  const publication=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Publish unavailable')!;
  expect(publication.disabled).toBe(true);
  expect(publication.title).toContain('acceptance changes only the working draft');
  expect(host.textContent).toContain('separate Recompute and Publish');
  const field=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Automatic change unavailable')!;
  expect(field.disabled).toBe(true);
  act(()=>{publication.click();field.click();});
  expect(generation).not.toHaveBeenCalled();
});
