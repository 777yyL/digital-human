import React,{useState} from 'react'
import {SpeechSettings} from './SpeechSettings'
import {API,Model} from './api'

type Param={key:string;label:string;number?:boolean;min?:number;max?:number;step?:string}
const params:Record<string,Param[]>={
 LLM:[{key:'temperature',label:'采样温度',number:true,min:0,max:2,step:'any'},{key:'max_tokens',label:'最大输出 Token',number:true,min:1,max:131072},{key:'top_p',label:'Top P',number:true,min:.001,max:1,step:'any'}],
 EMBEDDING:[{key:'dimensions',label:'向量维度',number:true,min:1,max:16000}],
 RERANK:[],ASR:[{key:'language',label:'识别语言代码'}],
 TTS:[{key:'voice',label:'音色 ID'},{key:'speed',label:'语速',number:true,min:.25,max:4,step:'any'},{key:'gain',label:'增益',number:true,min:-10,max:10,step:'any'},{key:'sample_rate',label:'采样率（Hz）',number:true,min:8000,max:192000}]
}
export function ModelEditor({model,api,done,close,initialKind,token}:{token:string;initialKind:string;model?:Model;api:API;done:()=>Promise<void>;close:()=>void}){
 const [kind,setKind]=useState(model?.kind||initialKind),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const [base,setBase]=useState(model?.base_url||'https://api.siliconflow.cn/v1'),[modelName,setModelName]=useState(model?.model||'')
 return <section className="sheet connectionForm"><form onSubmit={async e=>{
 e.preventDefault();setError('');setBusy(true)
 const d=new FormData(e.currentTarget),str=(k:string)=>String(d.get(k)||'').trim(),parameters:Record<string,number|string>={}
 for(const p of params[kind])if(str(p.key))parameters[p.key]=p.number?Number(str(p.key)):str(p.key)
 try{
 await api('admin/models'+(model?'/'+model.id:''),model?'PUT':'POST',{name:str('name'),kind,base_url:str('base_url'),model:str('model'),api_key:str('api_key')||undefined,credential_env:model?.credential_env,parameters,enabled:d.has('enabled'),system_prompt:kind==='LLM'?str('system_prompt')||null:undefined})
 await done();close()
 }catch(e){setError(String(e))}finally{setBusy(false)}
 }}><h2>{model?'编辑模型连接':'添加模型连接'}</h2><label>连接名称<input name="name" defaultValue={model?.name} required/></label><label>模型类型<select value={kind} disabled={!!model} onChange={e=>setKind(e.target.value)}>{Object.keys(params).map(k=><option key={k}>{k}</option>)}</select></label>
 <label>服务地址<input type="url" name="base_url" value={base} onChange={e=>setBase(e.target.value)} required/></label><label>模型 ID<input name="model" value={modelName} onChange={e=>setModelName(e.target.value)} required/></label>
 <label>供应商 API Key{model?.credential_configured?'（留空保留原值）':''}<input type="password" name="api_key" autoComplete="new-password" maxLength={4096}/></label>
 {kind==='LLM'&&<label>默认讲解提示词<textarea name="system_prompt" rows={5} maxLength={8000} defaultValue={model?.system_prompt} placeholder="留空使用安全生产体验中心讲解词预设"/></label>}
 {['ASR','TTS'].includes(kind)?<SpeechSettings key={kind+base+modelName} api={api} token={token} model={model} kind={kind} modelName={modelName} base={base}/>:params[kind].length>0&&<fieldset key={kind}><legend>推理参数</legend>{params[kind].map(p=><label key={p.key}>{p.label}<input name={p.key} type={p.number?'number':'text'} min={p.min} max={p.max} step={p.step} defaultValue={String(model?.parameters[p.key]??'')} placeholder="使用供应商默认值"/></label>)}</fieldset>}
 <label style={{display:'flex',alignItems:'center',gap:8}}><input style={{width:'auto'}} type="checkbox" name="enabled" defaultChecked={model?.enabled??true}/>启用该连接</label><p role="alert" className="error">{error}</p><footer><button type="button" disabled={busy} onClick={close}>取消</button><button disabled={busy} className="primary">保存</button></footer></form></section>
}
