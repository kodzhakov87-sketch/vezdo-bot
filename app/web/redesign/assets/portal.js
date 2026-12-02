(() => {
  'use strict';
  const lang=document.body.dataset.language, manager=document.body.dataset.mode==='manager';
  const $=id=>document.getElementById('portal-'+id);
  const states=['received','clarifying','searching','proposal','working','completed','waiting','cancelled'];
  let text,categories,account,nonce,busy=false,generation=0,firstLoad=true;
  const drafts=new Map();
  const say=message=>{$('feedback').textContent=message||'';};
  const node=(tag,content,cls)=>{const el=document.createElement(tag);if(content!==undefined)el.textContent=content;if(cls)el.className=cls;return el;};
  async function api(path,body){const r=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json','X-VEZDOM-Request':'1'},...(body===undefined?{}:{body:JSON.stringify(body)}),signal:AbortSignal.timeout(15000)});if(!r.ok)throw Object.assign(new Error('request_failed'),{status:r.status});return r.json();}
  const date=value=>new Intl.DateTimeFormat(lang==='me'?'sr-Latn-ME':lang,{dateStyle:'medium',timeStyle:'short'}).format(new Date(value*1000));
  function line(label,value){const p=node('p');p.append(node('strong',label+': '),document.createTextNode(value||'—'));return p;}
  function render(item){
    const card=node('article',undefined,'request-card');card.id='request-'+item.id;
    const top=node('div',undefined,'request-top');top.append(node('h2',text.number+' '+item.id),node('span',text[item.status]||text.received,'request-state'));card.append(top,node('p',date(item.created_at),'quiet'));
    card.append(node('p',text[item.status+'_help']||text.received_help));
    const info=node('div',undefined,'request-details');info.append(line(text.category,categories[item.category]||item.category),line(text.city,item.city));card.append(info,line(text.task,item.message));
    if(manager){card.append(line(text.contact,item.answers.contact),line(lang==='ru'?'Имя':lang==='me'?'Ime':'Name',item.answers.name));for(const key of ['timing','budget','details','payment'])if(item.answers[key])card.append(line({timing:'Когда / When',budget:'Бюджет / Budget',details:'Детали / Details',payment:'Оплата / Payment'}[key],item.answers[key]));card.append(node('p',(item.role==='partner'?text.role_partner:text.role_client)+' · '+item.language.toUpperCase(),'quiet'));}
    if(item.photo){const detail=node('details');detail.append(node('summary',text.photo));const image=node('img');image.alt=text.photo;image.loading='lazy';detail.addEventListener('toggle',()=>{if(detail.open&&!image.hasAttribute('src'))image.src='/api/portal/requests/'+encodeURIComponent(item.id)+'/photo';});detail.append(image);card.append(detail);}
    const detail=node('details');detail.append(node('summary',text.history));const history=node('ol',undefined,'request-history');
    for(const event of item.events){const li=node('li');const when=node('time',date(event.created_at));when.dateTime=new Date(event.created_at*1000).toISOString();li.append(node('strong',text[event.status]||text.received),when);if(event.note)li.append(node('p',event.note));history.append(li);}detail.append(history);card.append(detail);
    if(item.version===0)card.append(node('p',text.no_note,'quiet'));
    if(manager)edit(card,item);else{const a=node('a',text.reply);a.href='https://t.me/kodzha555';a.target='_blank';a.rel='noopener noreferrer';card.append(a);}
    return card;
  }
  function edit(card,item){
    const form=node('form',undefined,'request-edit'),label=node('label',text.status),select=node('select');select.required=true;
    for(const status of states){const option=node('option',text[status]);option.value=status;select.append(option);}select.value=drafts.get(item.id)?.status||item.status;label.append(select);
    const noteLabel=node('label',text.note),note=node('textarea');note.maxLength=1000;note.value=drafts.get(item.id)?.note||'';noteLabel.append(note);
    const publicNote=node('p',text.public,'quiet'),feedback=node('p','','form-status');feedback.setAttribute('role','status');const save=node('button',text.save,'btn');save.type='submit';
    form.append(label,noteLabel,publicNote,feedback,save);card.append(form);
    const draft=()=>{const old=drafts.get(item.id);if(!old||old.status!==select.value||old.note!==note.value)drafts.set(item.id,{status:select.value,note:note.value,mutation_id:crypto.randomUUID()});return drafts.get(item.id);};
    form.addEventListener('input',draft);form.addEventListener('change',draft);
    form.addEventListener('submit',async e=>{e.preventDefault();if(save.disabled)return;const value=draft();save.disabled=true;save.textContent=text.saving;feedback.textContent='';try{await api('/api/admin/requests/'+encodeURIComponent(item.id)+'/status',{...value,version:item.version});drafts.delete(item.id);await load();say(text.saved);}catch(error){feedback.textContent=error.status===409?text.conflict:text.error;}finally{save.disabled=false;save.textContent=text.save;}});
  }
  async function load(quiet=false){
    if(busy)return;busy=true;const own=++generation;$('requests').setAttribute('aria-busy','true');
    try{const data=await api(manager?'/api/admin/requests':'/api/portal/requests');if(own!==generation)return;const filter=$('filter').value;const items=data.requests.filter(item=>!filter||item.status===filter);$('requests').replaceChildren(...items.map(render));if(!items.length)$('requests').append(node('p',text.empty));if(!quiet)say(account.demo?text.demo:'');if(firstLoad){firstLoad=false;const target=document.getElementById(location.hash.slice(1));if(target?.classList.contains('request-card'))target.scrollIntoView({block:'start'});}}
    catch(error){if(own===generation)say(error.status===401||error.status===403?text.restricted:text.error);}
    finally{busy=false;$('requests').setAttribute('aria-busy','false');}
  }
  async function challenge(){nonce=(await api('/api/portal/challenge',{})).nonce;}
  function script(src){return new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=src;s.onload=resolve;s.onerror=reject;document.head.append(s);});}
  async function authenticate(data){
    $('login').disabled=true;
    try{await api('/api/portal/login',{...data,nonce});nonce=null;account=await api('/api/portal/session');showAccount();drafts.clear();await load();}
    catch{say(text.auth_error);await challenge().catch(()=>{});}
    finally{$('login').disabled=false;}
  }
  function showAccount(){
    $('identity').textContent=account.authenticated?text.signed+(account.name?' · '+account.name:''):'';
    $('device').textContent=account.authenticated?'':text.device;
    $('logout').hidden=!account.browser_session;$('login').hidden=account.authenticated||!account.bot_id;
    $('manager').hidden=!account.manager;
  }
  async function start(){
    try{
      const r=await fetch('/assets/portal-i18n.json?v=20261202-portal');if(!r.ok)throw Error();text=(await r.json())[lang];
      categories=text.categories||{};
      for(const [id,key] of [['intro','intro'],['login','login'],['logout','out'],['manager','manager'],['new','new'],['refresh','refresh'],['privacy','privacy'],['sync','sync'],['filter-text','filter']])$(id).textContent=text[key];
      if(manager)$('intro').textContent=text.manager_intro;
      document.querySelector('.langs a[href="/'+lang+'/'+(manager?'manager':'requests')+'"]').setAttribute('aria-current','page');
      $('filter-label').hidden=!manager;for(const status of ['',...states]){const option=node('option',status?text[status]:text.all);option.value=status;$('filter').append(option);}
      account=await api('/api/portal/session');showAccount();await load();
      $('refresh').onclick=()=>load();$('filter').onchange=()=>load();
      $('logout').onclick=async()=>{if(!account.authenticated&&!confirm(text.logout_warning))return;++generation;$('requests').replaceChildren();drafts.clear();try{await api('/api/portal/logout',{});location.reload();}catch{say(text.error);}};
      if(account.bot_id&&!account.authenticated){
        $('login').disabled=true;
        try{await challenge();await script('https://telegram.org/js/telegram-widget.js?22');$('login').disabled=false;
          $('login').onclick=()=>{say(text.auth_ready);window.Telegram.Login.auth({bot_id:account.bot_id,lang:lang==='ru'?'ru':'en'},user=>{if(user)authenticate({user});else say(text.auth_block);});};
          await script('https://telegram.org/js/telegram-web-app.js');
          if(window.Telegram?.WebApp?.initData)await authenticate({init_data:window.Telegram.WebApp.initData});
        }catch{say(text.auth_error);}
      }
      setInterval(()=>{if(document.visibilityState==='visible'&&(!manager||!drafts.size)&&!$('requests').contains(document.activeElement))load(true);},20000);
      setInterval(()=>{if(!account.authenticated)challenge().catch(()=>{});},480000);
      window.addEventListener('beforeunload',event=>{if(drafts.size){event.preventDefault();event.returnValue='';}});
    }catch{say(text?.error||'Could not load. Reload the page.');}
  }
  start();
})();
