/* One visible account entry. Role choices come only from authenticated server sessions. */
window.VezdomHeader={mount(language){
 const bar=document.querySelector('header .bar,header.r-header,header .wf-header');
 const links=bar?.querySelector('.langs,#r-langs,nav[aria-label="Language"]');
 if(!bar||!links)return {setLanguage(){},dispose(){},refresh(){}};
 const existing=bar.querySelector('.cabinet-control');
 if(existing?.cabinetController){existing.cabinetController.setLanguage(language);return existing.cabinetController;}
 const copy={ru:{language:'Язык',account:'Мой кабинет',client:'Кабинет клиента',provider:'Кабинет исполнителя',company:'Кабинет компании',admin:'Администрирование',choose:'Выбрать кабинет'},en:{language:'Language',account:'My account',client:'Customer account',provider:'Provider dashboard',company:'Company dashboard',admin:'Administration',choose:'Choose dashboard'},me:{language:'Jezik',account:'Moj nalog',client:'Nalog klijenta',provider:'Nalog izvođača',company:'Nalog kompanije',admin:'Administracija',choose:'Izaberite nalog'}};
 let allowed={client:true},closed=false;
 let label=bar.querySelector('.mobile-language');
 if(!label){label=document.createElement('label');label.className='mobile-language';const select=document.createElement('select');select.className='language-select';for(const lang of ['ru','en','me']){const o=document.createElement('option');o.value=lang;o.textContent=lang.toUpperCase();select.append(o);}label.append(select);links.after(label);}
 const select=label.querySelector('select');
 bar.querySelectorAll('.mobile-account').forEach(a=>a.remove());
 const control=document.createElement('div');control.className='cabinet-control';
 const primary=document.createElement('a');primary.className='cabinet-primary';primary.href='/'+language+'/requests';
 const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');
 const path=document.createElementNS(icon.namespaceURI,'path');path.setAttribute('d','M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a8 8 0 0 1 16 0v2');icon.append(path);primary.append(icon,document.createElement('span'));
 const menu=document.createElement('details');menu.className='cabinet-switch';const summary=document.createElement('summary');summary.textContent='⌄';const list=document.createElement('div');list.className='cabinet-options';menu.append(summary,list);control.append(primary,menu);links.before(control);
 const target=role=>role==='admin'?'/_office':role==='company'?'/'+language+'/car-rental/company':role==='provider'?'/'+language+'/provider':'/'+language+'/requests';
 function selected(){const context=document.body.dataset.workflowRole==='admin'||location.pathname.startsWith('/_office')?'admin':document.body.dataset.mode==='client'?'client':document.body.dataset.workflowRole==='provider'?'provider':document.body.dataset.rentalRole==='company'?'company':null;if(context&&allowed[context])return context;let saved;try{saved=localStorage.getItem('vezdom.cabinetRole');}catch{}if(saved&&allowed[saved])return saved;return ['admin','company','provider','client'].find(r=>allowed[r]);}
 function render(){const c=copy[language],role=selected();primary.href=target(role);primary.querySelector('span').textContent=c.account;primary.setAttribute('aria-label',c[role]);summary.setAttribute('aria-label',c.choose);select.value=language;select.setAttribute('aria-label',c.language);list.replaceChildren();const roles=['client','provider','company','admin'].filter(r=>allowed[r]===true);menu.hidden=roles.length<2;for(const r of roles){const a=document.createElement('a');a.href=target(r);a.textContent=c[r];if(r===role)a.setAttribute('aria-current','page');a.onclick=()=>{try{localStorage.setItem('vezdom.cabinetRole',r);}catch{}menu.open=false;};list.append(a);}}
 function setLanguage(lang){language=lang;render();}
 async function refresh(){try{const r=await fetch('/api/cabinets?version=2&lang='+language,{credentials:'same-origin',cache:'no-store'});if(r.ok){const result=await r.json();if(!closed){allowed=result;render();}}}catch{}}
 const change=()=>{if(select.value===language)return;const target=[...links.querySelectorAll('a')].find(a=>a.getAttribute('href')?.startsWith('/'+select.value+'/')||a.getAttribute('href')==='/'+select.value||a.dataset.wfLanguage===select.value||a.dataset.crmLang===select.value);target?.click();};
 const visible=()=>{if(document.visibilityState==='visible')refresh();};
 select.addEventListener('change',change);window.addEventListener('vezdom-session-change',refresh);document.addEventListener('visibilitychange',visible);render();refresh();
 const measure=()=>document.documentElement.style.setProperty('--site-header-height',Math.ceil(bar.closest('header').getBoundingClientRect().height)+'px');const observer=window.ResizeObserver?new ResizeObserver(measure):null;observer?.observe(bar.closest('header'));measure();
 const controller={setLanguage,refresh,dispose(){closed=true;observer?.disconnect();select.removeEventListener('change',change);window.removeEventListener('vezdom-session-change',refresh);document.removeEventListener('visibilitychange',visible);control.remove();}};control.cabinetController=controller;return controller;
}};
