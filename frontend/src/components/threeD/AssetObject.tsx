import React,{Suspense} from 'react';
import { Clone,Html,useGLTF } from '@react-three/drei';
import { assetObjectId } from './assetIdentity';

class AssetBoundary extends React.Component<{children:React.ReactNode;fallback:React.ReactNode},{failed:boolean}>{
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed?<>{this.props.fallback}<Html center><span className="rounded bg-red-950/90 px-2 text-[10px] text-red-200">3D asset unavailable</span></Html></>:this.props.children;}
}

function LoadedAsset({url,scale,onSelect}:{url:string;scale:number;onSelect?:(id:string)=>void}){
  const {scene}=useGLTF(url);
  // Clone scene nodes while retaining cached geometry; do not mutate the cached source.
  return <group onClick={event=>{
    const id=assetObjectId(event.object);
    if(id&&onSelect){event.stopPropagation();onSelect(id);}
  }}><Clone object={scene} scale={scale}/></group>;
}

export function AssetObject({url,scale=1,fallback=null,onSelect}:{url:string;scale?:number;fallback?:React.ReactNode;onSelect?:(id:string)=>void}){
  return <AssetBoundary key={url} fallback={fallback}><Suspense fallback={fallback}><LoadedAsset url={url} scale={scale} onSelect={onSelect}/></Suspense></AssetBoundary>;
}
