import {Backgrounds} from './Backgrounds'
import {Questions} from './Questions'
import {ExhibitMedia} from './ExhibitMedia'
import {ModelEditor} from './ModelEditor'
import React,{useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {client,Entry,KB,Model,Doc,Hit,Usage,labels,status} from './api'
import {Dialog,Editor,Field} from './Dialog'
import './style.css'
import {strategies} from './StrategyPreview'
import {Archive} from './Archive'
import {Side,Overview,Welcome,pages as sections} from './Workspace'
import './workspace.css'

function ModelProbe({model,api}:{model:Model;api:ReturnType<typeof client>}){
 const [pending,setPending]=useState(false)
 const [result,setResult]=useState('')
 async function test(){
  setPending(true)
  setResult('')
  try{
   const response=await api<{detail:string;latency_ms:number}>('admin/models/'+model.id+'/test','POST')
   setResult(`测试成功 · ${response.detail} · ${response.latency_ms} ms`)
  }catch(error){
   setResult('测试失败 · '+(error instanceof Error?error.message:String(error)))
  }finally{setPending(false)}
 }
 return <><button disabled={pending||!model.enabled||!model.credential_configured} onClick={test} title="使用已保存配置发起一次供应商调用，可能产生费用">{pending?'测试中…':'测试连接'}</button><small role="status">{result}</small></>
}

const field=(name:string,label:string,value:string,type?:string):Field=>({name,label,value,type})
const option=(name:string,label:string,value:string,options:[string,string][]):Field=>({name,label,value,options})
const enabled=(v=true)=>option('enabled','发布状态',String(v),[['true','启用'],['false','停用']])
function App(){
 const [key,setKey]=useState(''),[tab,go]=useState(0),[entries,E]=useState<Entry[]>([]),[models,M]=useState<Model[]>([]),[bases,B]=useState<KB[]>([]),[docs,D]=useState<Doc[]>([]),[usage,U]=useState<Usage[]>([]),[kb,K]=useState(''),[filter,F]=useState('all'),[search,S]=useState(''),[editor,edit]=useState<Editor|null>(null),[msg,note]=useState(''),[busy,wait]=useState(false),[hits,H]=useState<Hit[]|null>(null),[warnings,W]=useState(''),[query,Q]=useState(''),[mode,V]=useState('hybrid')
 const api=client(key),docSeq=useRef(0),pageSeq=useRef(0)
 async function run(fn:()=>Promise<void>){wait(true);note('');try{await fn()}catch(e){note(String(e))}finally{wait(false)}}
 async function loadDocs(id:string){const rev=++docSeq.current;const d=id?await api<Doc[]>('knowledge-bases/'+id+'/documents?limit=200'):[];if(rev===docSeq.current)D(d)}
 async function refresh(preferred=kb){const seq=++pageSeq.current;const [e,m,b,u]=await Promise.all([api<Entry[]>('admin/exhibit'),api<Model[]>('admin/models'),api<KB[]>('knowledge-bases'),api<Usage[]>('usage')]);if(seq!==pageSeq.current)return;E(e);M(m);B(b);U(u);const selected=b.some(x=>x.id===preferred)?preferred:b[0]?.id||'';K(selected);await loadDocs(selected)}
 useEffect(()=>{if(key)void run(refresh)},[key])
 const player=useRef<HTMLAudioElement|null>(null),playSeq=useRef(0)
 function stopAudio(){playSeq.current++;const p=player.current;if(p){p.pause();URL.revokeObjectURL(p.src);player.current=null}}
 useEffect(()=>()=>stopAudio(),[key,tab])
 async function play(id:string){stopAudio();const seq=playSeq.current;const r=await fetch('/v1/exhibit/'+id+'/audio',{headers:{Authorization:'Bearer '+key}});if(!r.ok)throw Error('音频读取失败 '+r.status);const blob=await r.blob();if(seq!==playSeq.current)return;const p=new Audio(URL.createObjectURL(blob));player.current=p;p.onended=()=>{if(player.current===p)stopAudio()};await p.play()}
 useEffect(()=>{if(!key||tab!==0||!entries.some(x=>x.audio_status==='pending'))return;let active=true;const timer=setTimeout(()=>{api<Entry[]>('admin/exhibit').then(rows=>{if(active)E(rows)}).catch(e=>{if(active&&key)note(String(e))})},3500);return()=>{active=false;clearTimeout(timer)}},[entries,key,tab])
 const [workspace,setWorkspace]=useState('讲解内容')
 function choose(id:string){K(id);D([]);H(null);W('');void run(()=>loadDocs(id))}
 function open(title:string,fields:Field[],save:(v:Record<string,string>)=>Promise<string|void>){edit({title,fields,save:async v=>{const selected=await save(v);await refresh(selected||kb)}})}
 function entry(x?:Entry){open(x?'编辑内容':'新增内容',[option('kind','内容类型',x?.kind||(filter!=='all'?filter:'area'),Object.entries(labels)),field('team','所属班组',x?.team||''),field('title','标题或问题',x?.title||''),field('content','讲解词或回答',x?.content||'','textarea'),field('position','播放顺序',String(x?.position??10),'number'),enabled(x?.enabled)],async v=>{const hex=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');const id=x?.id||hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.*)$/,'$1-$2-$3-$4-$5');await api('admin/exhibit/'+id,'PUT',{...v,enabled:v.enabled==='true',position:Number(v.position)})})}
 const [editingModel,setEditingModel]=useState<Model|null|undefined>(undefined)
 const [modelType,setModelType]=useState('全部')
 const visibleModels=models.filter(m=>modelType==='全部'||m.kind===modelType)
 function model(x?:Model){setEditingModel(x??null)}
 function library(){const ms=models.filter(m=>m.enabled&&m.kind==='EMBEDDING');if(!ms.length){note('创建知识库前，请先启用一个 Embedding 模型。');return}open('创建知识库',[field('name','知识库名称',''),field('namespace','命名空间','exhibition'),option('embedding_model_id','向量模型',ms[0].id,ms.map(m=>[m.id,m.name])),option('strategy','分段策略','auto',Object.entries(strategies)),field('chunk_size','分段字符数','900','number'),field('chunk_overlap','重叠字符数','150','number')],async v=>{const created=await api<KB>('knowledge-bases','POST',{...v,chunk_size:+v.chunk_size,chunk_overlap:+v.chunk_overlap});H(null);W('');return created.id})}
 function upload(path:string,file?:File){if(!file)return;void run(async()=>{const d=new FormData();d.append('file',file);await api(path,'POST',d);await refresh();note('上传完成')})}
 if(!key)return <Welcome enter={async (k,n)=>{await client(k)('admin/exhibit');go(n);setKey(k)}}/>
 const selector=<label className="inline">当前知识库<select value={kb} onChange={e=>choose(e.target.value)}>{bases.map(b=><option value={b.id} key={b.id}>{b.name}</option>)}</select></label>
 const filtered=entries.filter(x=>(filter==='all'||x.kind===filter)&&(x.title+x.content+(x.team||'')).includes(search))
 return <div className="shell"><Side current={tab} select={n=>{go(n);setEditingModel(undefined);note('')}}/><main className="desk"><header><span>安全生产体验中心　/　{sections[tab]??"工作台"}</span><div><a href="/docs/frontend" target="_blank" rel="noreferrer">接口文档</a>　<button onClick={()=>location.reload()}>退出登录</button></div></header>{tab===-1&&<><Overview select={go}/><section className="priorities"><h2 className="subhead">当前工作空间</h2>
 <button onClick={()=>go(0)}><span>已启用讲解与问答</span><b>{entries.filter(x=>x.enabled).length} 条　→</b></button>
 {kb&&<button onClick={()=>go(1)}><span>{bases.find(b=>b.id===kb)?.name} · 当前列表待建或待重建索引</span><b>{docs.filter(d=>['UPLOADED','STALE','FAILED'].includes(d.status)).length} 份　→</b></button>}
 <button onClick={()=>go(3)}><span>已启用但待配置凭据的模型</span><b>{models.filter(m=>m.enabled&&!m.credential_configured).length} 个　→</b></button>
 </section></>}<div className="heading" hidden={tab===-1}><h1>{sections[tab]}</h1>{tab===0&&workspace==='讲解内容'?<button className="primary" onClick={()=>entry()}>＋ 新增内容</button>:tab===1?<button className="primary" onClick={library}>＋ 创建知识库</button>:tab===3&&editingModel===undefined?<button className="primary" onClick={()=>model()}>＋ 添加模型</button>:null}</div>
 {msg&&<p role="status" className="notice">{msg}</p>}
 {tab===0&&<><nav className="contentNav" aria-label="内容编排视图">{['讲解内容','展区标注','数字人背景'].map(view=><button key={view} aria-pressed={workspace===view} onClick={()=>setWorkspace(view)}>{view}</button>)}</nav>
 {workspace==='展区标注'?<ExhibitMedia api={api} token={key} refresh={refresh}/>:workspace==='数字人背景'?<Backgrounds api={api} token={key}/>:<><div className="modelFilters" aria-label="讲解类型">{Object.entries({all:'全部',...labels}).map(([k,l])=><button key={k} onClick={()=>F(k)} aria-pressed={filter===k}>{l} <small>{entries.filter(x=>k==='all'||x.kind===k).length}</small></button>)}</div><section className="sheet"><div className="toolbar"><h2>{filter==='all'?'全部内容':labels[filter]}</h2><input aria-label="搜索内容" placeholder="搜索标题或正文" value={search} onChange={e=>S(e.target.value)}/></div>{filtered.map(x=><article key={x.id} className="entry"><strong className="seq">{String(x.position).padStart(2,'0')}</strong><div><small>{labels[x.kind]}　{x.team}　<span className={'pill '+(x.enabled?'on':'')}>{x.enabled?'启用':'停用'}</span></small><h3>{x.title}</h3><p>{x.content}</p><div className="tools"><button onClick={()=>entry(x)}>编辑</button> {x.kind==='faq'&&<label className="upload">{x.audio_type?'替换录音':'上传录音'}<input type="file" accept=".mp3,.wav,.ogg,.m4a" onChange={e=>upload('admin/exhibit/'+x.id+'/audio',e.target.files?.[0])}/></label>}{x.audio_status==='ready'&&<button onClick={()=>void run(()=>play(x.id))}>▶ 播放讲解</button>}{x.audio_status&&x.audio_status!=='pending'&&<button disabled={busy} onClick={()=>void run(async()=>{await api('admin/exhibit/'+x.id+'/regenerate','POST');await refresh()})}>重新生成 WAV</button>}{x.audio_status==='pending'&&<small>正在生成 WAV…</small>}{x.audio_status==='failed'&&<small role="alert">{x.audio_error}</small>}<button onClick={()=>{if(confirm('删除「'+x.title+'」？'))void run(async()=>{await api('admin/exhibit/'+x.id,'DELETE');await refresh()})}}>删除</button></div></div></article>)}{!filtered.length&&<p>暂无匹配的内容</p>}</section></>}</>}
 {tab===1&&<Archive key={kb} id={kb} api={api} bases={bases} models={models} choose={choose} recall={()=>go(2)}/>}
 {tab===2&&<section className="sheet">{selector}<form onSubmit={e=>{e.preventDefault();void run(async()=>{H(null);W('');const r=await api<{hits:Hit[];warnings:{reason:string}[]}>('retrieve','POST',{kb_ids:[kb],query,mode});H(r.hits);W(r.warnings.map(w=>w.reason).join(' '))})}}><label>检索问题<textarea required value={query} onChange={e=>Q(e.target.value)}/></label><label>召回方式<select value={mode} onChange={e=>V(e.target.value)}><option value="hybrid">混合召回</option><option value="keyword">关键词</option><option value="vector">向量</option></select></label><button disabled={!kb||busy} className="primary">{busy?'查询中…':'运行检索'}</button></form>{warnings&&<p>{warnings}</p>}{hits&&<><h2>命中 {hits.length} 个片段</h2>{hits.map(h=><article key={h.id}><small>得分 {h.score.toFixed(4)}</small><h3>{h.filename}</h3><p>{h.content}</p></article>)}</>}</section>}
 {tab===3&&editingModel!==undefined&&<ModelEditor token={key} model={editingModel??undefined} initialKind={modelType==='全部'?'EMBEDDING':modelType} api={api} done={refresh} close={()=>setEditingModel(undefined)}/>}
 {tab===3&&editingModel===undefined&&<><div className="modelFilters" aria-label="模型类型">{['全部','LLM','EMBEDDING','RERANK','ASR','TTS'].map(type=><button key={type} aria-pressed={type===modelType} onClick={()=>setModelType(type)}>{type} <small>{models.filter(m=>type==='全部'||m.kind===type).length}</small></button>)}</div>{!visibleModels.length&&<p>此类型尚未配置模型。</p>}<p>测试连接会向供应商发送一次小样本请求，按供应商规则计费。</p><div className="cards">{visibleModels.map(m=><section className="sheet" key={m.id}><small>{m.kind}</small><h2>{m.name}</h2><code>{m.model}</code><p>{m.enabled?'已启用':'已停用'} · {m.credential_configured?'凭据已配置':'待填写 API Key'}</p><div className="tools"><button onClick={()=>model(m)}>编辑连接</button><ModelProbe key={m.updated_at} model={m} api={api}/></div></section>)}</div></>}
 {tab===5&&<Questions api={api} models={models} bases={bases}/>}
 {tab===4&&<section className="sheet"><div className="toolbar"><h2>最近调用</h2><button onClick={()=>run(refresh)}>刷新</button></div>{usage.length?usage.map(u=><article key={u.id}><small>{u.kind} · {u.success?'成功':'失败'}</small><h3>{u.model}</h3><p>{new Date(u.created_at).toLocaleString()} · {u.latency_ms} ms · 输入 {u.input_tokens??'—'} / 输出 {u.output_tokens??'—'} Token</p></article>):<p>暂无调用记录。完成一次模型请求后，可在这里查看用量。</p>}</section>}
 </main>{editor&&<Dialog editor={editor} close={()=>edit(null)}/>}</div>
}
createRoot(document.getElementById('root')!).render(<App/>)
