import React,{useState} from 'react'
import {API,KB,Model} from './api'
type Answer={answer:string;citations?:{filename:string;page?:number;content:string}[];citation_warning?:string;answer_type?:string;warnings?:{reason:string}[]}
export function Questions({api,bases,models}:{api:API;bases:KB[];models:Model[]}){
 const llms=models.filter(m=>m.kind==='LLM'&&m.enabled&&m.credential_configured)
 const [model,M]=useState(''),[kb,K]=useState(''),[mode,V]=useState('知识库问答'),[question,Q]=useState(''),[busy,B]=useState(false)
 const [results,R]=useState<{label:string;text:string;ms:number;data?:Answer;error?:string}[]>([])
 const selected=model||llms[0]?.id,library=kb||bases[0]?.id
 async function ask(){
  B(true);R([])
  const text=question.trim()
  try{await Promise.all((mode==='并排对比'?['LLM 直答','知识库问答']:[mode]).map(async label=>{
   const start=performance.now()
   try{const data=label==='LLM 直答'?await api<Answer>('llm/ask','POST',{question:text,llm_model_id:selected}):await api<Answer>('chat','POST',{llm_model_id:selected,retrieval:{query:text,kb_ids:[library]}})
   R(old=>[...old,{label,text,ms:Math.round(performance.now()-start),data}])
   }catch(e){R(old=>[...old,{label,text,ms:Math.round(performance.now()-start),error:String(e)}])}
  }))}finally{B(false)}
 }
 return <><form className="sheet" onSubmit={e=>{e.preventDefault();void ask()}}><label>测试方式<select value={mode} onChange={e=>V(e.target.value)}>{['知识库问答','LLM 直答','并排对比'].map(x=><option key={x}>{x}</option>)}</select></label><label>语言模型<select value={selected||''} onChange={e=>M(e.target.value)}>{llms.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label>{mode!=='LLM 直答'&&<label>知识库<select value={library||''} onChange={e=>K(e.target.value)}>{bases.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></label>}<label>访客问题<textarea maxLength={4000} value={question} onChange={e=>Q(e.target.value)} placeholder="焊接现场旁边新增纸箱，还能继续作业吗？"/></label><button className="primary" disabled={busy||!selected||(!library&&mode!=='LLM 直答')||!question.trim()}>{busy?'正在回答…':'发送问题'}</button></form><div className="cards" aria-live="polite">{results.map(r=><section key={r.label} className="sheet"><small>{r.label} · {r.ms} ms</small><h3>{r.text}</h3><p style={{whiteSpace:'pre-wrap'}}>{r.data?.answer||r.error}</p>{r.data?.citation_warning&&<p>{r.data.citation_warning}</p>}{r.data?.warnings?.map((w,i)=><p key={i}>{w.reason}</p>)}{r.data?.citations?.map((c,i)=><details key={i}><summary>[{i+1}] {c.filename} {c.page?'· 第 '+c.page+' 页':''}</summary><p>{c.content}</p></details>)}</section>)}</div></>
}
