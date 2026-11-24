import React,{useEffect,useRef,useState} from 'react'

export const pages=['内容编排','知识资料','召回实验室','模型连接','调用记录','问答测试']
const paths=[
 'M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z',
 'M5 4h14v16H5z M8 8h8 M8 12h8 M8 16h5',
 'M3 6h7l2 2h9v12H3z',
 'M15.5 15.5l5 5 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
 'M6 3v18 M12 3v18 M18 3v18 M3 8h6 M9 15h6 M15 7h6',
 'M3 20h18 M6 16v-5 M12 16V4 M18 16V8',
 'M4 12h15 M13 6l6 6-6 6',
 'M5 20V4h11v5 M12 13h9 M18 10l3 3-3 3',
 'M5 9V5h14v4 M7 9h10v11H7z M10 13h4',
]
export function Icon({i,size=20}:{i:number;size?:number}){return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[i]}/></svg>}
export function Side({current,select}:{current:number;select:(n:number)=>void}){
 return <aside className="rail"><div className="identity"><b>◩</b><strong>展序</strong><span>运营台</span></div><nav aria-label="主导航"><label>工作空间</label><button className={current===-1?'active':''} onClick={()=>select(-1)}><Icon i={0}/>工作台</button>{pages.map((p,i)=><React.Fragment key={p}>{i===3&&<label>服务管理</label>}<button className={current===i?'active':''} onClick={()=>select(i)}><Icon i={i+1}/>{p}</button></React.Fragment>)}</nav><a className="docs" href="/docs"><Icon i={1} size={17}/> API 文档 ↗</a></aside>
}
function Gallery(){
 const ref=useRef<HTMLCanvasElement>(null)
 useEffect(()=>{const el=ref.current!,ctx=el.getContext('2d');if(!ctx)return
 const c=ctx;c.scale(2,2);const point=(x:number,y:number,z:number)=>[205+(x-y)*.9,111+(x+y)*.36-z]
 function poly(pts:number[][],fill:string,stroke='#50695c'){c.beginPath();pts.forEach(([x,y,z],i)=>{const [u,v]=point(x,y,z);i?c.lineTo(u,v):c.moveTo(u,v)});c.closePath();c.fillStyle=fill;c.fill();c.strokeStyle=stroke;c.lineWidth=.7;c.stroke()}
 function box(x:number,y:number,w:number,d:number,z:number,h:number,colors:string[]){poly([[x,y,z+h],[x+w,y,z+h],[x+w,y+d,z+h],[x,y+d,z+h]],colors[0]);poly([[x,y+d,z+h],[x+w,y+d,z+h],[x+w,y+d,z],[x,y+d,z]],colors[1]);poly([[x+w,y,z+h],[x+w,y+d,z+h],[x+w,y+d,z],[x+w,y,z]],colors[2])}
 const pale=['#ebefdb','#b4c9aa','#92ab94'],white=['#fff6dd','#e7d8b2','#c0b397'],coral=['#ffb07b','#ef8158','#bd6249']
 box(-90,-54,218,152,-7,7,pale);box(-90,-54,7,152,0,54,pale);box(-90,-54,218,6,0,54,pale)
 for(let i=0;i<5;i++)box(-69+i*38,-45,21,2,18,22,i===2?coral:white)
 box(-68,-15,58,32,0,10,white);box(-58,-8,34,16,10,13,coral)
 box(43,22,49,29,0,16,pale);box(48,25,36,5,16,29,white)
 box(-70,69,52,6,0,22,pale);box(20,73,69,5,0,9,pale)
 c.setLineDash([4,3]);c.strokeStyle='#c85c38';c.lineWidth=2;c.beginPath();[[0,96],[0,41],[-29,41],[-29,19]].forEach(([x,y],i)=>{const [u,v]=point(x,y,1);i?c.lineTo(u,v):c.moveTo(u,v)});c.stroke()
 return ()=>{el.width=800}
 },[])
 return <canvas ref={ref} width={800} height={390} className="gallery" role="img" aria-label="展厅展板、展台和参观动线轴测示意图"/>
}
export function Overview({select}:{select:(n:number)=>void}){
 return <><div className="pageTitle"><h1>运营工作台</h1></div><section className="feature"><div><small>展厅内容管理</small><h2>安全生产体验中心</h2><p>编排开机播报、区域讲解与标准问答。</p><button onClick={()=>select(0)}>进入内容编排 <Icon i={6} size={17}/></button></div><Gallery/></section><h2 className="subhead">常用工作</h2><div className="quick">{['管理知识资料','验证召回效果','配置模型连接'].map((v,i)=><button key={v} onClick={()=>select(i+1)}><span className={'glyph g'+i}><Icon i={i+2}/></span><strong>{v}</strong><small>{['导入文档、构建向量索引','查看命中片段与来源','管理语音与语言模型'][i]}</small><span className="corner">↗</span></button>)}</div></>
}
export function Welcome({enter}:{enter:(key:string,n:number)=>Promise<void>}){
 const [dest,setDest]=useState<number|null>(null),[err,error]=useState(''),[busy,setBusy]=useState(false),[health,setHealth]=useState('检查中')
 const ref=useRef<HTMLDialogElement>(null)
 useEffect(()=>{fetch('/health').then(r=>r.ok?r.json():Promise.reject()).then(d=>setHealth(d.status==='ok'?'服务在线':'服务异常')).catch(()=>setHealth('暂不可用'))},[])
 function open(n:number){error('');setDest(n);ref.current?.showModal()}
 return <div className="shell"><Side current={-1} select={n=>n<0?undefined:open(n)}/><main className="desk"><header><span>展序　/　工作台</span><button onClick={()=>open(-1)}>管理员登录</button></header><Overview select={open}/><section className="service"><span className={'dot '+(health==='服务在线'?'up':'')}/> API {health}<a href="/docs">查看接口文档 ↗</a></section></main><dialog ref={ref} onClose={()=>setDest(null)}><form onSubmit={async e=>{e.preventDefault();setBusy(true);error('');try{await enter(String(new FormData(e.currentTarget).get('key')).trim(),dest??0)}catch(x){error(String(x))}finally{setBusy(false)}}}><h2>连接工作空间</h2><p>登录后进入{dest===null||dest<0?'运营工作台':pages[dest]}。</p><label>管理员 Key<input autoFocus name="key" type="password" required placeholder="输入管理员 Key"/></label><p role="alert" className="error">{err}</p><footer><button disabled={busy} type="button" onClick={()=>ref.current?.close()}>取消</button><button disabled={busy} className="primary">进入工作台</button></footer></form></dialog></div>
}
