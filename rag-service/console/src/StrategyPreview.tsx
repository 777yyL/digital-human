import React,{useEffect,useRef,useState} from 'react'
import {API} from './api'

export const strategies:Record<string,string>={
 auto:'智能分析（按原文结构）', heading:'按章节标题', qa:'按问答对',
 recursive:'段落与句子优先', fixed:'固定长度'
}
type Sample={total:number;chunks:{ordinal:number;start:number;end:number;text:string;method:string}[]}
export function StrategyPreview({api,files,initial}:{api:API;files:{id:string;filename:string}[];initial:string}){
 const [id,select]=useState(''),[method,setMethod]=useState(initial)
 const [sample,show]=useState<Sample>(),[error,note]=useState(''),[busy,wait]=useState(false)
 const doc=files.find(f=>f.id===id)?.id||files[0]?.id
 const version=useRef(0)
 useEffect(()=>{version.current++;show(undefined);note('');wait(false)},[doc,method])
 async function preview(){
  const seq=++version.current
  wait(true);note('');show(undefined)
  try{
   const data=await api<Sample>('documents/'+doc+'/chunk-preview?strategy='+method)
   if(seq===version.current)show(data)
  }catch(e){if(seq===version.current)note(String(e))}
  finally{if(seq===version.current)wait(false)}
 }
 return <section className="strategyPreview"><h3>分段预览</h3><p>按库内长度和重叠设置试切原文。预览不修改索引，也不调用云模型。</p>
 <label>预览文档<select value={doc||''} onChange={e=>select(e.target.value)}>{files.map(f=><option key={f.id} value={f.id}>{f.filename}</option>)}</select></label>
 <label>试用策略<select value={method} onChange={e=>setMethod(e.target.value)}>{Object.entries(strategies).map(([v,name])=><option key={v} value={v}>{name}</option>)}</select></label>
 <button disabled={!doc||busy} onClick={preview}>{busy?'正在分析…':'预览分段'}</button>
 {error&&<p role="alert">{error}</p>}{sample&&<><p role="status">共 {sample.total} 段，当前展示 {sample.chunks.length} 段</p>{sample.chunks.map(s=><article key={s.ordinal}><small>第 {s.ordinal+1} 段 · {strategies[s.method]} · 字符 {s.start}–{s.end}</small><p>{s.text}</p></article>)}</>}</section>
}
