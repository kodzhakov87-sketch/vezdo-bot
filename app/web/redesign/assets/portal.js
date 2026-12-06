(() => {
  'use strict';
  let lang=document.body.dataset.language;
  const manager=document.body.dataset.mode==='manager',section=manager?'manager':'requests';
  const $=id=>document.getElementById('portal-'+id),states=['received','clarifying','searching','proposal','working','completed','waiting','cancelled'];
  let dictionary,text,categories,account,nonce,records=[],busy=false,generation=0,firstLoad=true,feedbackKey='',authReady=false,authPending=false,authAttempt=0,authTimer;
  let workflowUI,rentalUI,customerUI;
  let refreshState='idle';
  function refreshControl(state=refreshState){refreshState=state;const button=$('refresh');button.dataset.state=state;button.disabled=state==='loading';button.setAttribute('aria-busy',String(state==='loading'));button.textContent=text?.[state==='idle'?'refresh':'refresh_'+state]||text?.refresh||'';}
  const drafts=new Map(),scripts=new Map(),header=window.VezdomHeader?.mount(lang)||{setLanguage(){}};
  const node=(tag,content,cls)=>{const el=document.createElement(tag);if(content!==undefined)el.textContent=content;if(cls)el.className=cls;return el;};
  function word(tag,key,cls,suffix=''){const el=node(tag,(text[key]||key)+suffix,cls);el.dataset.portalText=key;if(suffix)el.dataset.suffix=suffix;return el;}
  function setWord(el,key){el.dataset.portalText=key;el.textContent=text[key]||key;}
  function say(key=''){feedbackKey=key;$('feedback').textContent=key?(text?.[key]||key):'';}
  const date=value=>new Intl.DateTimeFormat(lang==='me'?'sr-Latn-ME':lang,{dateStyle:'medium',timeStyle:'short'}).format(new Date(value*1000));
  function time(value){const el=node('time',date(value));el.dataset.timestamp=value;el.dateTime=new Date(value*1000).toISOString();return el;}
  async function api(path,body){const r=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json','X-VEZDOM-Request':'1'},...(body===undefined?{}:{body:JSON.stringify(body)}),signal:AbortSignal.timeout(15000)});if(!r.ok)throw Object.assign(new Error('request_failed'),{status:r.status});return r.json();}
  function line(key,value,category=false){const p=node('p'),v=node('span',value||'—');if(category)v.dataset.categoryLabel=category;p.append(word('strong',key,undefined,': '),v);return p;}
  const canManage=()=>manager&&(account?.manager||account?.demo);
  function showAccount(){
    const signed=Boolean(account?.authenticated),hasRequests=records.length>0;
    $('identity').textContent=signed?(account.auth_method==='email'?text.signed_email:text.signed)+(account.name?' · '+account.name:''):hasRequests?text.browser_requests:'';
    $('identity').hidden=!signed&&!hasRequests;$('device').textContent=signed?'':hasRequests?text.device:text.signin_help;$('device').hidden=signed;
    $('login').hidden=signed||!account?.bot_id;$('login').disabled=!authReady||authPending;$('login').setAttribute('aria-busy',String(authPending));
    $('logout').hidden=!signed;$('clear').hidden=signed||!hasRequests;$('manager').hidden=!account?.manager;
    $('refresh').hidden=!hasRequests&&!canManage();$('sync').hidden=!hasRequests;$('filter-label').hidden=!canManage();$('account').classList.toggle('is-signed',signed);
  }
  function render(item){
    const card=node('article',undefined,'request-card');card.id='request-'+item.id;
    const top=node('div',undefined,'request-top'),heading=node('h2');heading.append(word('span','number'),document.createTextNode(' '+item.id));
    top.append(heading,word('span',item.status,'request-state'));card.append(top,time(item.created_at),word('p',item.status+'_help'));
    const info=node('div',undefined,'request-details');info.append(line('category',categories[item.category],item.category),line('city',item.city));card.append(info,line('task',item.message));
    if(item.role==='partner')card.append(word('p','role_partner','quiet'));
    if(manager){card.append(line('contact',item.answers.contact),line('name',item.answers.name));for(const key of ['timing','budget','details','payment'])if(item.answers[key])card.append(line(key,item.answers[key]));card.append(node('p',item.language.toUpperCase(),'quiet'));edit(card,item);}
    if(item.photo){const detail=node('details');detail.dataset.detail='photo';detail.append(word('summary','photo'));const image=node('img');image.alt=text.photo;image.loading='lazy';detail.addEventListener('toggle',()=>{if(detail.open&&!image.hasAttribute('src'))image.src='/api/portal/requests/'+encodeURIComponent(item.id)+'/photo';});detail.append(image);card.append(detail);}
    const detail=node('details');detail.dataset.detail='history';detail.append(word('summary','history'));const history=node('ol',undefined,'request-history');
    for(const event of item.events){const li=node('li');li.append(word('strong',event.status),time(event.created_at));if(event.note)li.append(node('p',event.note));history.append(li);}detail.append(history);card.append(detail);
    if(item.version===0)card.append(word('p','no_note','quiet'));
    if(!manager){const a=word('a','reply');a.href='https://t.me/kodzha555';a.target='_blank';a.rel='noopener noreferrer';card.append(a);}return card;
  }
  function edit(card,item){
    const form=node('form',undefined,'request-edit'),label=node('label'),select=node('select');select.required=true;label.append(word('span','status'));
    for(const status of states){const o=word('option',status);o.value=status;select.append(o);}select.value=drafts.get(item.id)?.status||item.status;label.append(select);
    const noteLabel=node('label'),note=node('textarea');noteLabel.append(word('span','note'));note.maxLength=1000;note.value=drafts.get(item.id)?.note||'';noteLabel.append(note);
    const feedback=node('p','','form-status');feedback.setAttribute('role','status');const save=word('button','save','btn');save.type='submit';form.append(label,noteLabel,word('p','public','quiet'),feedback,save);card.append(form);
    const draft=()=>{const old=drafts.get(item.id);if(!old||old.status!==select.value||old.note!==note.value)drafts.set(item.id,{status:select.value,note:note.value,mutation_id:crypto.randomUUID()});return drafts.get(item.id);};
    form.addEventListener('input',draft);form.addEventListener('change',draft);
    form.addEventListener('submit',async e=>{e.preventDefault();if(save.disabled)return;const value=draft();save.disabled=true;setWord(save,'saving');feedback.textContent='';delete feedback.dataset.portalText;try{await api('/api/admin/requests/'+encodeURIComponent(item.id)+'/status',{...value,version:item.version});drafts.delete(item.id);await load();say('saved');}catch(error){setWord(feedback,error.status===409?'conflict':'error');}finally{save.disabled=false;setWord(save,'save');}});
  }
  function renderRecords(){
    const open=new Set([...$('requests').querySelectorAll('details[open]')].map(el=>el.closest('.request-card').id+':'+el.dataset.detail));
    const filter=$('filter').value,items=records.filter(item=>!filter||item.status===filter);$('requests').replaceChildren(...items.map(render));
    if(!items.length)$('requests').append(word('p',manager&&!canManage()?'restricted':records.length?'no_matches':account?.authenticated?'empty':'empty_browser'));
    for(const el of $('requests').querySelectorAll('details'))el.open=open.has(el.closest('.request-card').id+':'+el.dataset.detail);showAccount();
    if(firstLoad&&items.length){firstLoad=false;const target=document.getElementById(location.hash.slice(1));if(target?.classList.contains('request-card'))target.scrollIntoView({block:'start'});}
  }
  async function load(quiet=false,manual=false){
    if(busy)return;busy=true;let expired=false,success=false;const started=Date.now(),own=++generation;refreshControl('loading');$('requests').setAttribute('aria-busy','true');
    try{const current=await api('/api/portal/session');if(own!==generation)return;if(account?.authenticated&&!current.authenticated){drafts.clear();records=[];authReady=false;expired=true;}account=current;
      if(manager&&!canManage()){records=[];renderRecords();if(!quiet)say('');return;}
      const data=await api(manager?'/api/admin/requests':'/api/portal/requests');if(own!==generation)return;records=data.requests;success=true;renderRecords();if(!quiet)say(account.demo?'demo':'');
    }catch(error){if(own===generation){if(error.status===401||error.status===403){records=[];drafts.clear();renderRecords();}say(error.status===401||error.status===403?'restricted':'error');}}
    finally{if(manual)await new Promise(resolve=>setTimeout(resolve,Math.max(0,220-(Date.now()-started))));busy=false;$('requests').setAttribute('aria-busy','false');if(own===generation)refreshControl(success?'ok':'error');if(expired)prepareLogin();}
  }
  function applyLanguage(next){
    const x=scrollX,y=scrollY;lang=next;text=dictionary[lang];$('account').setAttribute('aria-label',lang==='ru'?'Вход в кабинет':lang==='me'?'Prijava na nalog':'Account sign-in');categories=text.categories||{};
    document.body.dataset.language=lang;document.documentElement.lang=lang==='me'?'cnr-Latn':lang;
    const title=manager?text.manager:text.my;document.title=title+' · VEZDOM';document.querySelector('h1').textContent=title;document.querySelector('.skip').textContent=title;$('requests').setAttribute('aria-label',title);
    for(const [id,key] of [['intro',manager?'manager_intro':'intro'],['login','login'],['logout','out'],['clear','clear_browser'],['manager','manager'],['new','new'],['refresh','refresh'],['privacy','privacy'],['sync','sync'],['filter-text','filter']])$(id).textContent=text[key];
    for(const a of document.querySelectorAll('[data-portal-home]')){a.href='/'+lang;a.querySelector('span').textContent=text.home;}
    for(const a of document.querySelectorAll('.brand'))a.href='/'+lang;
    for(const a of document.querySelectorAll('.langs a')){a.toggleAttribute('aria-current',a.href.includes('/'+lang+'/'+section));if(a.hasAttribute('aria-current'))a.setAttribute('aria-current','page');}
    $('new').href='/'+lang+'#request';$('manager').href='/_office';
    for(const el of document.querySelectorAll('[data-portal-text]'))el.textContent=(text[el.dataset.portalText]||el.dataset.portalText)+(el.dataset.suffix||'');
    for(const el of document.querySelectorAll('[data-timestamp]'))el.textContent=date(Number(el.dataset.timestamp));
    for(const el of document.querySelectorAll('[data-category-label]'))el.textContent=categories[el.dataset.categoryLabel]||el.dataset.categoryLabel;
    for(const image of $('requests').querySelectorAll('img'))image.alt=text.photo;
    workflowUI?.setLanguage(lang);rentalUI?.setLanguage(lang);customerUI?.setLanguage(lang);header.setLanguage(lang);refreshControl();showAccount();say(feedbackKey);window.scrollTo({left:x,top:y,behavior:'instant'});
  }
  function navigateLanguage(next,push=true,restored){
    if(!dictionary[next])return;
    if(push){history.replaceState({portal:true,x:scrollX,y:scrollY},'',location.href);history.pushState({portal:true,x:scrollX,y:scrollY},'','/'+next+'/'+section+location.hash);}
    applyLanguage(next);if(restored)window.scrollTo({left:restored.x||0,top:restored.y||0,behavior:'instant'});
  }
  document.addEventListener('click',event=>{const a=event.target.closest('.langs a');if(!a||event.button||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;const m=new URL(a.href).pathname.match(/^\/(ru|en|me)\/(requests|manager)$/);if(m&&m[2]===section){event.preventDefault();if(m[1]!==lang)navigateLanguage(m[1]);}});
  window.addEventListener('popstate',event=>{const m=location.pathname.match(/^\/(ru|en|me)\/(requests|manager)$/);if(m&&m[2]===section)navigateLanguage(m[1],false,event.state);});
  history.scrollRestoration='manual';history.replaceState({portal:true,x:scrollX,y:scrollY},'',location.href);
  async function challenge(){nonce=(await api('/api/portal/challenge',{})).nonce;}
  function script(src){if(!scripts.has(src))scripts.set(src,new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=src;s.onload=resolve;s.onerror=()=>{scripts.delete(src);reject(Error('script_failed'));};document.head.append(s);}));return scripts.get(src);}
  async function authenticate(data,attemptNonce){
    authPending=true;showAccount();
    try{await api('/api/portal/login',{...data,nonce:attemptNonce});nonce=null;account=await api('/api/portal/session');records=[];drafts.clear();await load();await workflowUI?.refresh();await rentalUI?.refresh();window.dispatchEvent(new Event('vezdom-session-change'));}
    catch{say('auth_error');await challenge().catch(()=>{});}finally{authPending=false;showAccount();}
  }
  window.addEventListener('vezdom-session-change',()=>{load().catch(()=>{});rentalUI?.refresh();});
  async function prepareLogin(){
    if(!account.bot_id||account.authenticated)return;authReady=false;showAccount();
    try{await challenge();await script('https://telegram.org/js/telegram-widget.js?22');authReady=true;showAccount();await script('https://telegram.org/js/telegram-web-app.js');if(window.Telegram?.WebApp?.initData)await authenticate({init_data:window.Telegram.WebApp.initData},nonce);}
    catch{authReady=false;say('auth_error');showAccount();}
  }
  async function signOut(){
    if(!account.authenticated&&!confirm(text.logout_warning))return;customerUI?.clear();++generation;++authAttempt;clearTimeout(authTimer);records=[];drafts.clear();$('requests').replaceChildren();
    try{await api('/api/portal/logout',{});account=await api('/api/portal/session');authPending=false;renderRecords();say('');await workflowUI?.refresh();await rentalUI?.refresh();await challenge();window.dispatchEvent(new Event('vezdom-session-change'));await prepareLogin();}catch{say('error');}
  }
  async function start(){
    try{
      const response=await fetch('/assets/portal-i18n.json?v=20261205-accounts');if(!response.ok)throw Error();dictionary=await response.json();text=dictionary[lang];categories=text.categories||{};
      const all=word('option','all');all.value='';$('filter').append(all);for(const status of states){const o=word('option',status);o.value=status;$('filter').append(o);}
      account=await api('/api/portal/session');applyLanguage(lang);await load();
      $('refresh').onclick=()=>load(false,true);$('filter').onchange=renderRecords;$('logout').onclick=signOut;$('clear').onclick=signOut;
      $('login').onclick=()=>{
        if(!authReady||authPending)return;const id=++authAttempt,attemptNonce=nonce;authPending=true;showAccount();say('auth_ready');clearTimeout(authTimer);
        authTimer=setTimeout(()=>{if(id===authAttempt){++authAttempt;authPending=false;say('auth_timeout');showAccount();}},120000);
        try{window.Telegram.Login.auth({bot_id:account.bot_id,lang:lang==='ru'?'ru':'en'},user=>{if(id!==authAttempt)return;clearTimeout(authTimer);authPending=false;if(user)authenticate({user},attemptNonce);else{say('auth_cancelled');showAccount();}});}
        catch{clearTimeout(authTimer);authPending=false;say('auth_block');showAccount();}
      };
      if(!manager&&window.VezdomWorkflow){const root=node('section');root.dataset.accountSection='services';$('requests').after(root);try{workflowUI=await window.VezdomWorkflow.mount(root,'client',lang);document.body.classList.add('has-workflow');}catch{root.remove();}}
      if(!manager&&window.VezdomRentalBookings){const rentals=node('section');rentals.dataset.accountSection='rentals';$('requests').after(rentals);try{rentalUI=await window.VezdomRentalBookings.mount(rentals,lang);}catch{rentals.remove();}}
      if(!manager&&window.VezdomCustomerAccount){const overview=node('section');$('intro').after(overview);try{customerUI=await window.VezdomCustomerAccount.mount(overview,lang);}catch{overview.remove();}}
      await prepareLogin();
      setInterval(()=>{if(document.visibilityState==='visible'&&(records.length||account.authenticated)&&(!manager||!drafts.size)&&!$('requests').contains(document.activeElement))load(true);},20000);
      setInterval(()=>{if(!account.authenticated&&!authPending)challenge().catch(()=>{});},480000);
      window.addEventListener('beforeunload',event=>{if(drafts.size){event.preventDefault();event.returnValue='';}});
    }catch{say(text?'error':'Could not load. Reload the page.');}
  }
  start();
})();
