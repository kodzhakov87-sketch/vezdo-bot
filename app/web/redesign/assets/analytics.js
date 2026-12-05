(() => {
  let config=null,loading=false,lastPage='',page={};
  const allowed=()=>location.hostname==='vezdom.com'&&page.public&&page.consent;
  const cleanQuery=()=>{const out=new URLSearchParams();for(const key of ['utm_source','utm_medium','utm_campaign','utm_content']){const value=new URLSearchParams(location.search).get(key);if(value)out.set(key,value.slice(0,100));}return out.size?'?'+out.toString():'';};
  const url=()=>`/${page.language}/${page.screen==='detail'?'property/'+encodeURIComponent(page.property):page.screen==='home'?'':page.screen==='service'?'services/'+encodeURIComponent(page.slug):page.screen}`+cleanQuery();
  function send(name,data={}){
    if(!allowed()||!config||!window.umami)return;
    const safe={language:page.language,screen:page.screen};if(page.service)safe.service=page.service;
    for(const key of ['property','photo','kind','channel','seconds'])if(data[key]!==undefined)safe[key]=data[key];
    try{Promise.resolve(window.umami.track(props=>({...props,url:url(),referrer:document.referrer?new URL(document.referrer).origin:'',title:'VEZDOM',...(name?{name,data:safe}:{})}))).catch(()=>{});}catch{}
  }
  async function load(){
    if(loading||config||!allowed())return;loading=true;
    try{
      const response=await fetch('/static/analytics-config.json',{cache:'no-store'});if(!response.ok)throw Error('disabled');
      const value=await response.json();if(!/^[a-f0-9-]{36}$/.test(value.website))throw Error('invalid config');config=value;
      const script=document.createElement('script');script.src='/metrics/script.js';script.dataset.websiteId=value.website;script.dataset.hostUrl=location.origin+'/metrics';script.dataset.autoTrack='false';script.dataset.autoPageview='false';
      // The hook stops an already loaded tracker immediately after consent is withdrawn.
      window.vezdomAnalyticsFilter=(type,payload)=>allowed()?payload:null;script.dataset.beforeSend='vezdomAnalyticsFilter';
      script.onload=()=>{lastPage='';view();};script.onerror=()=>{config=null;loading=false;};document.head.append(script);
    }catch{loading=false;}
  }
  function view(){if(!allowed()){lastPage='';return;}if(!window.umami){load();return;}const current=url();if(current===lastPage)return;lastPage=current;send();if(page.screen==='detail')send('property_view',{property:page.property});}
  window.vezdomAnalytics={page(value){page=value;view();},event:send};
  document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(!a)return;const href=a.getAttribute('href')||'';let channel;if(/wa.me|whatsapp/i.test(href))channel='whatsapp';else if(/t.me\//.test(href))channel='telegram';else if(/^viber:/i.test(href))channel='viber';else if(/^tel:/i.test(href))channel='phone';if(channel)send('contact_click',{channel});},true);
  // Visible time is recorded in 15-second intervals, never while the app is backgrounded.
  let tick=performance.now();setInterval(()=>{const now=performance.now(),elapsed=now-tick;tick=now;if(document.visibilityState==='visible'&&elapsed>=14000&&elapsed<20000)send('engaged_time',{seconds:15});},15000);
  document.addEventListener('visibilitychange',()=>{tick=performance.now();});
})();

