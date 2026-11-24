export const presets=['alex','benjamin','charles','david','anna','bella','claire','diana']
import React,{useEffect,useRef,useState} from 'react'
import {API,Model} from './api'

export function SpeechSettings({api,model,kind,token,modelName,base}:{api:API;model?:Model;kind:string;token:string;modelName:string;base:string}){
 const sf=base.replace(/\/$/,'')==='https://api.siliconflow.cn/v1'
 const known=sf&&['FunAudioLLM/CosyVoice2-0.5B','fnlp/MOSS-TTSD-v0.5'].includes(modelName)
 const saved=model?.parameters||{}
 const [voice,V]=useState(String(saved.voice||'')),[speed,S]=useState(String(saved.speed??1)),[gain,G]=useState(String(saved.gain??0))
 const [custom,C]=useState<{name:string;id:string}[]>([]),[msg,M]=useState(''),[busy,B]=useState(false),[audio,A]=useState(''),[text,T]=useState('欢迎来到安全生产体验中心，请跟随讲解员有序参观。'),[file,F]=useState<File>()
 const url=useRef(''),abort=useRef(new AbortController())
 useEffect(()=>{const ctl=new AbortController();abort.current=ctl;return()=>{ctl.abort();URL.revokeObjectURL(url.current)}},[])
 function ready(form:HTMLFormElement){
  const d=new FormData(form)
  if(!model?.enabled||base.replace(/\/$/,'')!==model.base_url||modelName!==model.model||d.get('api_key'))throw Error('请先保存并启用当前模型连接，再进行在线测试或同步')
  return d
 }
 async function action(form:HTMLFormElement,sync=false){
  M('');B(true)
  try{
   const d=ready(form)
   if(sync){const rows=await api<{id:string;name:string}[]>('admin/models/'+model!.id+'/voices');C(rows);M('已同步 '+rows.length+' 个账户音色');return}
   let path='/v1/models/'+model!.id+'/invoke'
   const headers:Record<string,string>={Authorization:'Bearer '+token}
   let body:FormData|string
   if(kind==='TTS'){
    if(!text.trim())throw Error('请填写试听文本')
    const parameters:Record<string,string|number>={}
    for(const k of ['voice','speed','gain','sample_rate'])if(d.get(k))parameters[k]=k==='voice'?String(d.get(k)):Number(d.get(k))
    path='/v1/admin/models/'+model!.id+'/speech-preview';headers['Content-Type']='application/json';body=JSON.stringify({text,parameters})
   }else{if(!file)throw Error('请选择录音');body=new FormData();body.append('file',file);if(d.get('language'))body.append('language',String(d.get('language')))}
   const response=await fetch(path,{method:'POST',headers,body,signal:abort.current.signal})
   if(!response.ok)throw Error((await response.json()).error||'调用失败')
   if(kind==='ASR'){const r=await response.json();M(r.text||'未识别到文字')}
   else{const blob=await response.blob();URL.revokeObjectURL(url.current);url.current=URL.createObjectURL(blob);A(url.current);M('试听已生成')}
  }catch(e){M(String(e))}finally{B(false)}
 }
 return <fieldset><legend>{kind==='TTS'?'讲解声音':'识别测试'}</legend>
 {kind==='TTS'?<>
 <label>音色<select value={voice} onChange={e=>V(e.target.value)}><option value="">选择或填写音色</option>
 {known&&<optgroup label="系统预设">{presets.map(v=><option key={v} value={modelName+':'+v}>{v}</option>)}</optgroup>}
 {custom.length>0&&<optgroup label="账户音色">{custom.map(v=><option key={v.id} value={v.id}>{v.name}</option>)}</optgroup>}
 {voice&&!(known&&presets.some(v=>modelName+':'+v===voice))&&!custom.some(v=>v.id===voice)&&<option>{voice}</option>}</select></label>
 <label>音色 ID<input name="voice" value={voice} onChange={e=>V(e.target.value)}/></label>
 {sf&&model&&<button type="button" disabled={busy} onClick={e=>action(e.currentTarget.form!,true)}>同步账户音色</button>}
 {([['speed','语速（倍）',speed,S,.25,4],['gain','增益（dB）',gain,G,-10,10]] as const).map(([key,label,val,set,min,max])=><label key={key}>{label}<input type="range" min={min} max={max} step=".05" value={val} onChange={e=>set(e.target.value)}/><input name={key} type="number" min={min} max={max} step="any" value={val} onChange={e=>set(e.target.value)}/></label>)}
 <label>采样率（Hz）<input type="number" name="sample_rate" defaultValue={String(saved.sample_rate??'')} placeholder={known?'32000 或 44100':'供应商默认'}/></label>
 <label>试听文本<textarea maxLength={300} value={text} onChange={e=>T(e.target.value)}/></label></>:<>
 {(!sf||saved.language!=null)&&<label>识别语言代码<input name="language" defaultValue={String(saved.language||'')}/></label>}
 <label>测试录音<input type="file" accept="audio/*,.mp4" onChange={e=>F(e.target.files?.[0])}/></label></>}
 <button type="button" disabled={!model||busy} onClick={e=>action(e.currentTarget.form!)}>{busy?'请求中…':kind==='TTS'?'生成试听':'识别录音'}</button>
 {!model&&<small>保存连接后可在线测试。</small>}<p role="status">{msg}</p>{audio&&<audio controls src={audio}/>}</fieldset>
}
