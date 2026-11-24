import React,{useEffect,useRef,useState} from 'react'
import {API} from './api'

type Picture={id:string;name:string;url:string;kind:string}

function Thumbnail({picture,token}:{picture:Picture;token:string}){
 const [src,setSrc]=useState(''),[failed,setFailed]=useState(false)
 useEffect(()=>{
  const controller=new AbortController()
  let objectUrl=''
  fetch(picture.url,{headers:{Authorization:'Bearer '+token},signal:controller.signal})
   .then(async response=>{if(!response.ok)throw Error();const blob=await response.blob()
    if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setSrc(objectUrl)}})
   .catch(()=>{if(!controller.signal.aborted)setFailed(true)})
  return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)}
 },[picture.url,token])
 return <div className="bgThumb">{src?<img src={src} alt={picture.name}/>:failed?'预览读取失败':'读取中…'}</div>
}

export function Backgrounds({api,token}:{api:API;token:string}){
 const [pictures,setPictures]=useState<Picture[]>([]),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[errors,setErrors]=useState<string[]>([])
 const picker=useRef<HTMLInputElement>(null)
 const list=async()=>(await api<{images:Picture[]}>('exhibit/config')).images.filter(p=>p.kind==='background')
 useEffect(()=>{let active=true;list().then(rows=>{if(active)setPictures(rows)}).catch(e=>{if(active)setErrors([String(e)])});return()=>{active=false}},[token])
 async function upload(files:File[]){
  if(!files.length||busy)return
  setBusy(true);setErrors([]);let count=0
  const failed:string[]=[]
  for(const [i,file] of files.entries()){
   setMessage('正在上传 '+(i+1)+' / '+files.length+' · '+file.name)
   const data=new FormData();data.append('file',file)
   try{const result=await api<{id:string}>('admin/exhibit-images/background','POST',data)
    setPictures(rows=>[...rows,{id:result.id,name:file.name,kind:'background',url:'/v1/exhibit/images/'+result.id}]);count++
   }catch(e){failed.push(file.name+' · '+String(e))}
  }
  setErrors(failed);setMessage('已上传 '+count+' 张'+(failed.length?'，失败 '+failed.length+' 张':''));setBusy(false)
 }
 async function remove(p:Picture){
  if(!confirm('删除背景「'+p.name+'」？'))return
  setBusy(true);setErrors([])
  try{await api('admin/exhibit-images/'+p.id,'DELETE');setPictures(rows=>rows.filter(x=>x.id!==p.id));setMessage('已删除 '+p.name)}
  catch(e){setErrors([String(e)])}finally{setBusy(false)}
 }
 return <section className="sheet"><div className="galleryHead"><div><h2>背景图库 <small>{pictures.length} 张</small></h2><p>支持多选 PNG、JPEG，每张最大 10 MiB。</p></div>
 <button className="primary" disabled={busy} onClick={()=>picker.current?.click()}>＋ 上传背景</button>
 <input hidden ref={picker} aria-label="选择背景图片" type="file" multiple accept="image/png,image/jpeg" onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';void upload(files)}}/></div>
 <div role="status">{message}</div>{errors.map((e,i)=><p role="alert" key={i}>{e}</p>)}
 {pictures.length?<div className="bgGrid">{pictures.map(p=><figure key={p.id}><Thumbnail picture={p} token={token}/><figcaption><strong>{p.name}</strong><button disabled={busy} aria-label={'删除 '+p.name} onClick={()=>void remove(p)}>删除</button></figcaption></figure>)}</div>:<p>暂无背景图片</p>}</section>
}
