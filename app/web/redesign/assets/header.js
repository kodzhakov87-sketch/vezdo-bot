/* Shared shell controller. Page adapters retain routing and translation ownership. */
window.VezdomHeader={mount(initialLanguage){
 const header=document.querySelector('.site-header'),bar=header?.querySelector('.bar');
 if(!bar)return {setLanguage(){},dispose(){},refresh(){}};
 if(bar.shellController){bar.shellController.setLanguage(initialLanguage);return bar.shellController;}
 let language=initialLanguage,closed=false,meta=null;
 const menu=bar.querySelector('.site-menu'),languageMenu=bar.querySelector('.language-menu'),control=bar.querySelector('[data-account-control]'),wide=matchMedia('(min-width:1200px)');
 const copy=()=>window.VezdomConfig.shell[language];
 const label=(key)=>copy()[key]||key;
 const node=(tag,text,cls)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;};
 const route=(name)=>window.VezdomConfig.routes[name].replace('{lang}',language);
 const path=lang=>location.pathname.endsWith('/sign-in')&&!location.pathname.startsWith('/_office')?bar.querySelector('[data-site-language="'+lang+'"]').getAttribute('href'):location.pathname.startsWith('/_office')?location.pathname+'?lang='+lang:location.pathname.replace(/^\/(ru|en|me)(?=\/|$)/,'/'+lang)+location.hash;
 function updatePrimary(){const primary=bar.querySelector('[data-shell-primary]'),home=route('home');const provider=location.pathname.endsWith('/partners')||location.pathname.includes('/provider');if(provider){const cabinet=Boolean(meta?.provider)||location.pathname.endsWith('/provider/profile');primary.href=cabinet?route('provider'):meta?.authenticated?route('profile'):route('sign_in')+'?intent=provider';primary.textContent=label(cabinet?'provider':'profile');}else{primary.href=home+'#request';primary.textContent=label('task');}}
 function account(){
  updatePrimary();control.replaceChildren();const signed=meta?.authenticated,service=meta?.admin||meta?.company;const registration=bar.querySelector('[data-menu-register]');if(registration)registration.hidden=Boolean(signed||service);
  if(!signed&&!service){const login=node('a',label('sign_in'),'btn btn-outline');login.href=route('sign_in');login.dataset.shellSignIn='';const register=node('a',label('register'),'account-register');register.href=route('sign_in')+'?intent=register';register.dataset.shellRegister='';control.append(login,register);return;}
  const roles=['client','provider','company','admin'].filter(role=>meta[role]===true&&(role!=='client'||signed));
  if(roles.length===1){const a=node('a',label('account'),'btn btn-outline');a.href=meta.destinations[roles[0]].replace(/^\/(ru|en|me)(?=\/|$)/,'/'+language);control.append(a);}
  else{const details=node('details',undefined,'account-switch'),summary=node('summary',label('account')),list=node('div',undefined,'account-options');summary.setAttribute('aria-label',label('choose'));for(const role of roles){const a=node('a',label(role));a.href=meta.destinations[role].replace(/^\/(ru|en|me)(?=\/|$)/,'/'+language);list.append(a);}details.append(summary,list);control.append(details);}
  if(meta.display_name){const name=node('span',meta.display_name,'account-name');control.append(name);}
  const logout=node('button',label('logout'),'account-logout');logout.type='button';logout.onclick=async()=>{logout.disabled=true;try{if(signed)await window.VezdomAuth.logout();else{const response=await fetch(meta.admin?'/api/workflow/admin/logout':'/api/rentals/logout',{method:'POST',credentials:'same-origin',headers:{'X-VEZDOM-Request':'1','Content-Type':'application/json'},body:'{}'});if(!response.ok)throw Error();window.dispatchEvent(new Event('vezdom-session-change'));}await refresh();}finally{logout.disabled=false;}};control.append(logout);
  // A logout remains reachable on mobile inside the account menu.
  if(!wide.matches){const details=control.querySelector('details')||node('details',undefined,'account-switch');if(!details.parentNode){const a=control.querySelector('a');details.append(node('summary',label('account')));const options=node('div',undefined,'account-options');options.append(a,logout);details.append(options);control.prepend(details);}else details.querySelector('.account-options').append(logout);}
 }
 function setLanguage(next){
  if(!window.VezdomConfig.languages[next])return;language=next;document.body.dataset.language=language;
  for(const el of document.querySelectorAll('[data-shell-label]'))el.textContent=label(el.dataset.shellLabel);
  for(const a of document.querySelectorAll('.langs a[data-site-language]')){const lang=a.dataset.siteLanguage;a.href=path(lang);a.toggleAttribute('aria-current',lang===language);if(lang===language)a.setAttribute('aria-current','page');}
  bar.querySelector('[data-shell-current-language]').textContent=window.VezdomConfig.languages[language].name;bar.querySelector('.language-code').textContent=language.toUpperCase();languageMenu.querySelector('summary').setAttribute('aria-label',label('language'));
  menu.querySelector('summary').setAttribute('aria-label',label('menu'));menu.querySelector('nav').setAttribute('aria-label',label('menu'));const home=route('home');for(const brand of document.querySelectorAll('.site-header .brand,.site-footer .brand'))brand.href=home;
  const targets={home,register:route('sign_in')+'?intent=register',services:home+'#services',how:home+'#how',customers:home,providers:route('partners'),requests:route('customer'),privacy:route('privacy')};
  for(const a of document.querySelectorAll('[data-shell-nav],.site-footer [data-shell-label],.site-header a[data-shell-label],.workspace-back')){const key=a.dataset.shellNav||a.dataset.shellLabel;if(targets[key])a.href=targets[key];if(a.dataset.shellNav)a.textContent=label(key);}
  const address=document.querySelector('.site-footer address');if(address)address.textContent=window.VezdomConfig.countries[window.VezdomConfig.default_country].translations[language].address;

  account();window.VezdomConsent?.refresh(language);
 }
 async function refresh(){try{const response=await fetch('/api/cabinets?version=2&lang='+language,{credentials:'same-origin',cache:'no-store'});if(response.ok){const result=await response.json();if(!closed&&JSON.stringify(meta)!==JSON.stringify(result)){meta=result;account();}}}catch{}}
 function responsive(){menu.open=wide.matches;account();}
 const closeMenus=except=>{for(const details of header.querySelectorAll('details[open]'))if(details!==except&&(details!==menu||!wide.matches))details.open=false;};
 const toggle=event=>{if(event.target.open)closeMenus(event.target);};
 const click=event=>{if(event.target.closest('.langs a'))languageMenu.open=false;if(event.target.closest('.site-nav a')&&!wide.matches)menu.open=false;if(!header.contains(event.target))closeMenus(null);};
 const key=event=>{if(event.key!=='Escape')return;for(const d of header.querySelectorAll('details[open]'))if(d!==menu||!wide.matches){d.open=false;d.querySelector('summary').focus();}};
 const visible=()=>{if(document.visibilityState==='visible')refresh();};
 header.addEventListener('toggle',toggle,true);document.addEventListener('click',click);document.addEventListener('keydown',key);window.addEventListener('vezdom-session-change',refresh);document.addEventListener('visibilitychange',visible);wide.addEventListener('change',responsive);
 const measure=()=>document.documentElement.style.setProperty('--site-header-height',Math.ceil(header.getBoundingClientRect().height)+'px');const observer=window.ResizeObserver?new ResizeObserver(measure):null;observer?.observe(header);
 window.VezdomConsent?.mount(language);setLanguage(language);responsive();measure();refresh();
 const controller={setLanguage,refresh,dispose(){closed=true;observer?.disconnect();header.removeEventListener('toggle',toggle,true);document.removeEventListener('click',click);document.removeEventListener('keydown',key);window.removeEventListener('vezdom-session-change',refresh);document.removeEventListener('visibilitychange',visible);wide.removeEventListener('change',responsive);window.VezdomConsent?.dispose();}};bar.shellController=controller;return controller;
}};
window.VezdomHeader.mount(document.body.dataset.language||document.documentElement.lang||'ru');
