import React,{useEffect,useRef,useState} from 'react'
export type Field={name:string;label:string;value:string;type?:string;options?:[string,string][]}
export type Editor={title:string;fields:Field[];save:(v:Record<string,string>)=>Promise<void>}
export function Dialog({editor,close}:{editor:Editor;close:()=>void}){
 const [kind,setKind]=useState(editor.fields.find(f=>f.name==='kind')?.value)
 const ref=useRef<HTMLDialogElement>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 useEffect(()=>{ref.current?.showModal()},[])
 return <dialog ref={ref} onCancel={e=>{e.preventDefault();if(!busy)close()}}><form onSubmit={async e=>{e.preventDefault();const v=Object.fromEntries(new FormData(e.currentTarget)) as Record<string,string>;setBusy(true);try{await editor.save(v);close()}catch(err){setError(String(err))}finally{setBusy(false)}}}><h2>{editor.title}</h2>{editor.fields.filter(f=>f.name!=='team'||kind==='briefing').map(f=><label key={f.name}>{f.label}{f.options?<select onChange={e=>{if(f.name==='kind')setKind(e.target.value)}} name={f.name} defaultValue={f.value}>{f.options.map(([v,t])=><option key={v} value={v}>{t}</option>)}</select>:f.type==='textarea'?<textarea required name={f.name} defaultValue={f.value}/>:<input required={f.type!=='password'} autoComplete={f.type==='password'?'new-password':undefined} type={f.type||'text'} name={f.name} defaultValue={f.value}/>}</label>)}<p className="error" role="alert">{error}</p><footer><button type="button" disabled={busy} onClick={close}>取消</button><button className="primary" disabled={busy}>保存</button></footer></form></dialog>
}
