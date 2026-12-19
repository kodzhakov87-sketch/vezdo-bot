/* Exercise cancellation races, rather than duplicating the implementation. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const source=fs.readFileSync('app/web/redesign/assets/auth.js','utf8');
function setup(){
 const window=new EventTarget(),timers=new Map(),requests=[];let sequence=0,callback,blocked=null;
 const context={window,Event,navigator:{},AbortSignal,Map,Error,JSON,Promise,
  setTimeout(fn,ms){const id=++sequence;timers.set(id,{fn,ms});return id;},clearTimeout(id){timers.delete(id);},
  document:{createElement(){return {remove(){}};},head:{append(script){queueMicrotask(()=>script.onload());}}},
  fetch:async(path,options)=>{requests.push(path);if(blocked?.path===path)await blocked.promise;return {ok:true,json:async()=>path==='/api/portal/session'?{bot_id:123,authenticated:false}:path==='/api/portal/challenge'?{nonce:'nonce'}:{ok:true}};},
 };
 window.Telegram={Login:{auth(_,fn){callback=fn;}}};vm.runInNewContext(source,context);
 return {auth:window.VezdomAuth,requests,timers,window,get callback(){return callback;},block(path){let release;const promise=new Promise(resolve=>release=resolve);blocked={path,promise};return release;}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('cancelled Telegram callback cannot sign in after logout',async()=>{
 const env=setup();const signing=env.auth.telegram();const rejected=assert.rejects(signing,{code:'cancelled'});await tick();const late=env.callback;
 await env.auth.logout();late({id:500});await rejected;await tick();
 assert.equal(env.auth.pending,false);assert.ok(env.requests.includes('/api/portal/logout'));assert.ok(!env.requests.includes('/api/portal/login'));
});
test('timeout clears pending and ignores a later callback',async()=>{
 const env=setup();const signing=env.auth.telegram();const rejected=assert.rejects(signing,{code:'timeout'});await tick();const late=env.callback;
 [...env.timers.values()].find(timer=>timer.ms===120000).fn();await rejected;late({id:500});await tick();
 assert.equal(env.auth.pending,false);assert.ok(!env.requests.includes('/api/portal/login'));
});
test('logout waits for a submitted login then removes that session',async()=>{
 const env=setup(),release=env.block('/api/portal/login');const signing=env.auth.telegram();const rejected=assert.rejects(signing,{code:'cancelled'});await tick();env.callback({id:500});await tick();
 const logout=env.auth.logout();await tick();assert.ok(!env.requests.includes('/api/portal/logout'));release();await rejected;await logout;
 assert.ok(env.requests.indexOf('/api/portal/login')<env.requests.indexOf('/api/portal/logout'));
});
test('cancelled popup is reusable and successful sign-in emits one change',async()=>{
 const env=setup();let changes=0;env.window.addEventListener('vezdom-session-change',()=>changes++);
 const first=env.auth.telegram();const rejected=assert.rejects(first,{code:'cancelled'});await tick();env.callback(false);await rejected;
 const second=env.auth.telegram();await tick();env.callback({id:500});await second;
 assert.equal(changes,1);assert.equal(env.auth.pending,false);
});
test('abandoning an unsubmitted popup preserves the browser session',async()=>{
 const env=setup();const signing=env.auth.telegram();const rejected=assert.rejects(signing,{code:'cancelled'});await tick();await env.auth.abandon();await rejected;
 assert.ok(!env.requests.includes('/api/portal/logout'));
});
test('abandoning a submitted email verification clears the resulting session',async()=>{
 const env=setup(),release=env.block('/api/workflow/email/verify');const signing=env.auth.emailVerify('test@example.test','123456');const rejected=assert.rejects(signing,{code:'cancelled'});await tick();
 const abandoned=env.auth.abandon();release();await rejected;await abandoned;
 assert.ok(env.requests.includes('/api/portal/logout'));
});
