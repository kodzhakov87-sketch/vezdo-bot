/* Shared session operations. UI modules own presentation, never authentication. */
(() => {
 'use strict';
 let generation=0,pending=false,cancelWidget=null,loginRequest=null;
 const scripts=new Map(),channel=typeof BroadcastChannel==='function'?new BroadcastChannel('vezdom-session'):null;
 const error=code=>Object.assign(new Error(code),{code});
 function state(){window.dispatchEvent(new Event('vezdom-auth-state'));}
 function cancel(){++generation;cancelWidget?.();cancelWidget=null;pending=false;state();}
 function changed(){window.dispatchEvent(new Event('vezdom-session-change'));channel?.postMessage('changed');}
 channel?.addEventListener('message',event=>{cancel();if(event.data==='changed')window.dispatchEvent(new Event('vezdom-session-change'));});
 async function api(path,body){const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json','X-VEZDOM-Request':'1'},...(body===undefined?{}:{body:JSON.stringify(body)}),signal:AbortSignal.timeout(20000)});if(!response.ok)throw Object.assign(error('request_failed'),{status:response.status});return response.json();}
 function script(src){if(!scripts.has(src))scripts.set(src,new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=src;const timer=setTimeout(()=>{scripts.delete(src);s.remove();reject(error('script_timeout'));},15000);s.onload=()=>{clearTimeout(timer);resolve();};s.onerror=()=>{clearTimeout(timer);scripts.delete(src);s.remove();reject(error('script_failed'));};document.head.append(s);}));return scripts.get(src);}
 const locked=callback=>navigator.locks?navigator.locks.request('vezdom-session-mutation',callback):callback();
 async function commit(path,value,own){
  const task=locked(async()=>{if(own!==generation)throw error('cancelled');const result=await api(path,value);if(own!==generation)throw error('cancelled');changed();return result;});
  loginRequest=task;
  try{return await task;}finally{if(loginRequest===task)loginRequest=null;}
 }
 async function telegram(language='ru'){
  cancel();const own=generation;pending=true;state();
  try{
   const meta=await api('/api/portal/session');if(!meta.bot_id)throw error('unavailable');
   const {nonce}=await api('/api/portal/challenge',{});await script('https://telegram.org/js/telegram-widget.js?22');
   if(own!==generation)throw error('cancelled');
   const user=await new Promise((resolve,reject)=>{let settled=false;const finish=(value,reason)=>{if(settled)return;settled=true;clearTimeout(timer);cancelWidget=null;reason?reject(error(reason)):resolve(value);};const timer=setTimeout(()=>finish(null,'timeout'),120000);cancelWidget=()=>finish(null,'cancelled');try{window.Telegram.Login.auth({bot_id:meta.bot_id,lang:language==='ru'?'ru':'en'},value=>{if(own!==generation)return;finish(value,value?null:'cancelled');});}catch{finish(null,'blocked');}});
   return await commit('/api/portal/login',{nonce,user},own);
  }finally{if(own===generation){pending=false;state();}}
 }
 async function miniApp(){
  await script('https://telegram.org/js/telegram-web-app.js');const init_data=window.Telegram?.WebApp?.initData;if(!init_data)return false;
  cancel();const own=generation,payload=await api('/api/portal/challenge',{});
  await commit('/api/portal/login',{init_data,nonce:payload.nonce},own);return true;
 }
 async function emailCode(email){return api('/api/workflow/email/code',{email});}
 async function emailVerify(email,code,link=false){cancel();const own=generation;pending=true;state();try{return await commit('/api/workflow/email/verify',{email,code,link:link===true},own);}finally{if(own===generation){pending=false;state();}}}
 async function logout(){cancel();channel?.postMessage('invalidate');await loginRequest?.catch(()=>{});await locked(()=>api('/api/portal/logout',{}));changed();}
 async function abandon(){const submitted=Boolean(loginRequest);cancel();if(submitted)await logout();}
 window.VezdomAuth={telegram,miniApp,emailCode,emailVerify,logout,cancel,abandon,session:()=>api('/api/portal/session'),get pending(){return pending;}};
 window.addEventListener('pagehide',cancel);
})();
