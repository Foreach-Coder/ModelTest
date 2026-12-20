// Migrated behavior from ModelTrace, MIT Copyright (c) 2026 xqy2006.
export const escapeDubiasHtml = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const probability=value=>typeof value==='number'&&Number.isFinite(value)?`${(value*100).toFixed(1)}%`:'—';
export function renderDubiasResult(payload){
 const a=payload.analysis, ranked=['scored','partial'].includes(a.decision)&&a.results?.length;
 const states={scored:'检测完成',partial:'仅排名',unscorable:'没有可评分的有效回答',not_model:'未通过输出检查'};
 const e=escapeDubiasHtml;
 const rows=ranked?a.results.map((r,i)=>`<tr><td>${i+1}</td><td>${e(r.display_name||r.model)}</td><td>${e(r.family_name)}</td><td>${typeof r.score==='number'?r.score.toFixed(4):'—'}</td><td>${probability(r.probability)}</td></tr>`).join(''):'';
 return `<h2>${e(states[a.decision]||'检测结果')}</h2><div class="result-summary"><div>库内第一候选<strong>${ranked?e(a.prediction_name||a.prediction):'—'}</strong></div><div>库内置信度<strong>${a.decision==='scored'?probability(a.probability):'—'}</strong></div><div>有效回答<strong>${Number(a.used_outputs)||0}/3</strong></div></div>${rows?`<div class="table-wrap"><table><thead><tr><th>排名</th><th>模型</th><th>家族</th><th>排名分数</th><th>概率</th></tr></thead><tbody>${rows}</tbody></table></div>`:''}<p class="muted">指纹库版本：${e(payload.bank_built_at||'—')}</p>${payload.errors?.length?`<details><summary>错误详情</summary>${payload.errors.map(x=>`<p>挑战 ${e(x.attempt)}：${e(x.message)}</p>`).join('')}</details>`:''}<details><summary>完整诊断</summary><pre>${e(JSON.stringify(payload,null,2))}</pre></details>`;
}
export async function runDubiasAutomatic({configuration,request,onProgress=()=>{},transport='api',delay=ms=>new Promise(r=>setTimeout(r,ms)),isActive=()=>true,onContext=()=>{}}){
 const base='/modules/dubias/api';
 if(!['api','codex','dsh'].includes(transport))throw Error('测试方式无效');
 const retries=transport==='api'?0:(configuration.retries??1), concurrency=configuration.concurrency??(transport==='dsh'?1:3);
 if(!Number.isInteger(retries)||retries<0||retries>3||!Number.isInteger(concurrency)||concurrency<1||concurrency>3)throw Error('并发或重试次数无效');
 let context, expired=false;
 const active=()=>isActive()&&!expired;
 try{
  context=await request(`${base}/contexts`,{...configuration,mode:transport});onContext(context.context_id);
  const states=context.challenges.map(()=> 'pending'), outputs=[],errors=[],sessions=[]; let next=0;
  const report=()=>onProgress({states:[...states],outputs:[...outputs],errors:[...errors]});
  const worker=async()=>{
   while(next<context.challenges.length&&active()){
    const index=next++,c=context.challenges[index];states[index]='working';report();
    for(let attempt=0;attempt<=retries&&active();attempt++){
     try{
      const sample=await request(`${base}/probe`,{context_id:context.context_id,challenge_id:c.id});
      if(sample.accepted){outputs.push({challenge_id:c.id});states[index]='done';if(sample.transport_session_id)sessions.push({challenge:index+1,id:sample.transport_session_id});break;}
      states[index]='invalid';errors.push({attempt:index+1,message:`有效数字 ${sample.parsed_numbers}/${sample.minimum_numbers}`});
     }catch(error){states[index]='error';errors.push({attempt:index+1,message:error.message});if(error.status===410){expired=true;throw error;}}
     if(attempt<retries&&active()){await delay(1000);states[index]='working';}
    }
    report();
   }
  };
  const settled=await Promise.allSettled(Array.from({length:concurrency},worker));
  const failure=settled.find(r=>r.status==='rejected');
  if(failure)throw failure.reason;
  if(!isActive())throw Error('页面已离开');
  if(!outputs.length){
   const error = Error('没有获得有效回答。');
   error.errors = errors;
   throw error;
  }
  return {...await request(`${base}/analyze`,{context_id:context.context_id,outputs}),errors,sessions};
 }finally{if(context){await request(`${base}/contexts/${context.context_id}`,undefined,'DELETE').catch(()=>{});onContext(null);}}
}

export function renderDubiasFailure(error) {
  const escape = escapeDubiasHtml;
  const details = (error.errors || []).map(item =>
    `<p>挑战 ${escape(item.attempt)}：${escape(item.message)}</p>`).join('');
  return `<h2>${escape(error.message)}</h2>${details
    ? `<details><summary>错误详情</summary>${details}</details>` : ''}`;
}
