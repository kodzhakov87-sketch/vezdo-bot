/* Consent and dock visibility work on every shell, without a request-form dependency. */
window.VezdomConsent=(()=>{
 let language='ru',observer=null,nearForm=false,choice=null,returnFocus=null,banner=null,cleanups=[];
 function refresh(next=language){language=next;const publicPage=Boolean(document.body.dataset.screen||document.body.dataset.rentalRole==='public');const live=location.hostname==='vezdom.com';
  window.vezdomAnalytics?.page({screen:document.body.dataset.screen||'car-rental',slug:document.body.dataset.serviceSlug,service:document.body.dataset.serviceCategory,language,property:'',public:live&&publicPage,consent:choice==='accept'});
  if(banner&&!banner.dataset.explicit)banner.hidden=Boolean(choice)||!live||!publicPage;
  const dock=document.querySelector('.dock');if(dock)dock.hidden=nearForm||Boolean(banner&&!banner.hidden);
 }
 function save(value){choice=value;try{localStorage.setItem('vezdom.cookies',JSON.stringify({choice,date:Date.now(),version:2}));}catch{}delete banner.dataset.explicit;banner.hidden=true;refresh();returnFocus?.focus({preventScroll:true});}
 function mount(next){dispose();language=next;nearForm=false;choice=null;banner=document.querySelector('.cookies');
  try{const stored=JSON.parse(localStorage.getItem('vezdom.cookies')||'null');if(stored?.version===2&&Date.now()-stored.date<183*86400000&&['accept','reject'].includes(stored.choice))choice=stored.choice;}catch{}
  if(!banner)return;
  const click=event=>{if(event.target.closest('[data-cookie-settings],#cookie-settings')){returnFocus=event.target.closest('button');banner.dataset.explicit='true';banner.hidden=false;refresh();banner.querySelector('button')?.focus();}if(event.target.closest('#cookie-accept'))save('accept');if(event.target.closest('#cookie-reject'))save('reject');};
  const storage=event=>{if(event.key!=='vezdom.cookies')return;try{choice=JSON.parse(event.newValue)?.choice||null;}catch{choice=null;}refresh();};
  document.addEventListener('click',click);window.addEventListener('storage',storage);cleanups.push(()=>document.removeEventListener('click',click),()=>window.removeEventListener('storage',storage));
  const form=document.querySelector('#request-form');if(form&&'IntersectionObserver' in window){observer=new IntersectionObserver(entries=>{nearForm=entries[0].isIntersecting;refresh();});observer.observe(form);}
  refresh();
 }
 function dispose(){observer?.disconnect();observer=null;cleanups.forEach(fn=>fn());cleanups=[];}
 return {mount,refresh,dispose,get accepted(){return choice==='accept';}};
})();
