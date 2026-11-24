import React,{useEffect,useRef,useState} from 'react'
import {API,Entry} from './api'
type Pic={id:string;kind:string;name:string;url:string}
type Config={images:Pic[];regions:{entry_id:string;image_id:string;points:number[][]}[];entries:Entry[]}
export function ExhibitMedia({api,token,refresh}:{api:API;token:string;refresh:()=>Promise<void>}){
 const [cfg,C]=useState<Config>(),[url,U]=useState(''),[error,E]=useState(''),[busy,B]=useState(false)
 const [points,P]=useState<number[][]>([]),[area,A]=useState('')
 const [mode,setMode]=useState('框选'),[saved,notice]=useState('')
 const anchor=useRef<number[]|null>(null)
 const coordinate=(e:React.PointerEvent<HTMLDivElement>)=>{
  const box=e.currentTarget.getBoundingClientRect()
  return [Math.min(1,Math.max(0,(e.clientX-box.left)/box.width)),Math.min(1,Math.max(0,(e.clientY-box.top)/box.height))]
 }
 function rectangle(start:number[],end:number[]){return [start,[end[0],start[1]],end,[start[0],end[1]]]}
 async function load(){C(await api<Config>('exhibit/config'))}
 useEffect(()=>{load().catch(e=>E(String(e)))},[])
 const map=cfg?.images.find(i=>i.kind==='map')
 useEffect(()=>{U('');P([]);if(!map)return;const ctl=new AbortController();let blob=''
 fetch(map.url,{headers:{Authorization:'Bearer '+token},signal:ctl.signal}).then(async r=>{if(!r.ok)throw Error('图片读取失败');const data=await r.blob();if(!ctl.signal.aborted){blob=URL.createObjectURL(data);U(blob)}}).catch(e=>{if(!ctl.signal.aborted)E(String(e))})
 return ()=>{ctl.abort();if(blob)URL.revokeObjectURL(blob)}},[map?.id,token])
 async function run(fn:()=>Promise<unknown>){B(true);E('');try{await fn();await load();await refresh()}catch(e){E(String(e))}finally{B(false)}}
 function upload(kind:string,file?:File){if(!file)return;const f=new FormData();f.append('file',file);void run(()=>api('admin/exhibit-images/'+kind,'POST',f))}
 return <section className="sheet"><h2>展区标注</h2>{error&&<p role="alert">{error}</p>}
 {!map&&<label>上传展区图（PNG / JPEG）<input disabled={busy} type="file" accept="image/png,image/jpeg" onChange={e=>upload('map',e.target.files?.[0])}/></label>}
 {map&&<><div className="tools">{['框选','多边形'].map(m=><button key={m} disabled={busy} aria-pressed={mode===m} className={mode===m?'primary':''} onClick={()=>{if(mode!==m){P([]);setMode(m)}}}>{m}</button>)}</div>
 <p>{mode==='框选'?'按住并拖动，松开完成框选。':'沿展区轮廓依次点击，至少选择三个顶点。'}</p>
 {url&&<div style={{position:'relative',width:'fit-content',maxWidth:'100%',cursor:'crosshair',touchAction:'none',userSelect:'none'}}
 onPointerDown={e=>{if(busy||!e.isPrimary||e.button!==0)return;notice('');const pt=coordinate(e);if(mode==='多边形'){if(points.length<256)P([...points,pt]);return}anchor.current=pt;e.currentTarget.setPointerCapture(e.pointerId)}}
 onPointerMove={e=>{if(anchor.current&&e.isPrimary)P(rectangle(anchor.current,coordinate(e)))}}
 onPointerCancel={()=>{anchor.current=null;P([])}}
 onPointerUp={e=>{if(!anchor.current||!e.isPrimary)return;const start=anchor.current,end=coordinate(e);anchor.current=null;const box=e.currentTarget.getBoundingClientRect()
 if(Math.abs(start[0]-end[0])*box.width<4||Math.abs(start[1]-end[1])*box.height<4){
 const hit=cfg?.regions.slice().reverse().find(region=>{
  let inside=false
  region.points.forEach(([x,y],i)=>{
   const [prevX,prevY]=region.points[(i+region.points.length-1)%region.points.length]
   if((y>end[1])!==(prevY>end[1]) && end[0]<(prevX-x)*(end[1]-y)/(prevY-y)+x)inside=!inside
  })
  return inside
 });if(hit){A(hit.entry_id);P([])}return}
 P(rectangle(start,end))}}>
 <img draggable={false} src={url} alt={map.name} style={{display:'block',maxWidth:'100%',maxHeight:600}}/>
 <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" style={{position:'absolute',inset:0,width:'100%',height:'100%',pointerEvents:'none'}}>
 {cfg?.regions.map(r=><g key={r.entry_id} data-area={r.entry_id} style={{pointerEvents:"auto"}}><polygon points={r.points.map(([x,y])=>x*1000+','+y*1000).join(' ')} fill={area===r.entry_id?"#168c7288":"#277b6555"} stroke="#216f5b" strokeWidth="3"/><text x={r.points[0][0]*1000} y={r.points[0][1]*1000+20} fontSize="22">{cfg.entries.find(e=>e.id===r.entry_id)?.title}</text></g>)}
 <polygon points={points.map(([x,y])=>x*1000+','+y*1000).join(' ')} fill="#efa53755" stroke="#c66a12" strokeWidth="3"/>{points.map(([x,y],i)=><circle key={i} cx={x*1000} cy={y*1000} r="5" fill="#ae520b"/>)}</svg></div>}
 {(points.length>0||area)&&<div className="tools"><label>关联展区<select disabled={busy} value={area} onChange={e=>A(e.target.value)}><option value="">请选择展区</option>{cfg?.entries.filter(e=>e.kind==='area').map(e=><option value={e.id} key={e.id}>{e.title}</option>)}</select></label>
 {mode==='多边形'&&points.length>0&&<button disabled={busy} onClick={()=>P(points.slice(0,-1))}>撤回顶点</button>}
 <button disabled={points.length<3||!area||busy} className="primary" onClick={()=>run(async()=>{await api('admin/exhibit-images/'+map.id+'/regions/'+area,'PUT',{points});notice('已保存 · '+cfg?.entries.find(e=>e.id===area)?.title);P([]);A('')})}>{cfg?.regions.some(r=>r.entry_id===area)?'更新此展区轮廓':'保存标注'}</button>
 <button disabled={busy} onClick={()=>{A('');P([])}}>取消</button></div>}<p role="status">{saved}</p>
 <button disabled={busy} onClick={()=>{if(confirm('删除展区图？请先删除关联的讲解分区。'))void run(()=>api('admin/exhibit-images/'+map.id,'DELETE'))}}>删除展区图</button></>}
 </section>
}
