export interface Entry {id:string;kind:string;title:string;content:string;position:number;enabled:boolean;team?:string;audio_status?:string;audio_error?:string;audio_type:string|null}
export interface Model {system_prompt?:string;updated_at:string;id:string;name:string;kind:string;base_url:string;model:string;credential_env:string;parameters:Record<string,unknown>;enabled:boolean;credential_configured:boolean}
export interface KB {id:string;name:string;namespace:string}
export interface Doc {id:string;filename:string;status:string;error?:string}
export interface Hit {id:string;filename:string;content:string;score:number;page:number|null}
export interface Usage {id:number;model:string;kind:string;latency_ms:number;success:boolean;created_at:string;input_tokens:number|null;output_tokens:number|null}
export function client(key:string){return async function request<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const headers:Record<string,string>={Authorization:'Bearer '+key};const multipart=body instanceof FormData
 if(body&&!multipart)headers['Content-Type']='application/json'
 const r=await fetch('/v1/'+path,{method,headers,body:multipart?body:body?JSON.stringify(body):undefined})
 const v=await r.json()
 if(!r.ok){
  const fields=v.fields?.map((f:{message:string;location:string[]})=>[f.location.slice(1).join('.'),f.message.replace(/^Value error, /,'')].filter(Boolean).join(' · '))
  throw Error(fields?.join('；')||v.error||'请求失败 '+r.status)
 }
 return v
}}
export type API=ReturnType<typeof client>
export const labels:Record<string,string>={startup:'开机播报',area:'区域讲解',briefing:'班前会微宣讲',faq:'标准问答'}
export const status:Record<string,string>={UPLOADED:'待建索引',READY:'可检索',QUEUED:'排队中',INDEXING:'索引中',STALE:'待重建',FAILED:'索引失败',CANCELLED:'已取消'}
