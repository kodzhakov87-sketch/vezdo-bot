/* A single progressive auth dialog. Real links retain the server-rendered fallback. */
(() => {
 'use strict';
 let dialog=null,language='ru',intent='login',target='',opener=null,epoch=0,busy=false,finished=false;
 let email='',code='',stage='send',feedback='',feedbackTone='';
 const config=()=>window.VezdomConfig;
 const text=key=>config().auth[language][key]||key;
 const node=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;};
 const route=name=>config().routes[name].replace('{lang}',language);
 function destination(value){if(!value)return '';try{const url=new URL(value,location.origin);if(url.origin!==location.origin||url.search||!/^\/(ru|en|me)(?:\/(?:requests|provider(?:\/profile)?|partners|car-rental(?:\/company)?|services\/[a-z-]+))?\/?$/.test(url.pathname)||/[^A-Za-z0-9_-]/.test(url.hash.slice(1)))return '';return url.pathname+url.hash;}catch{return '';}}
 function status(value='',tone=''){feedback=value;feedbackTone=tone;const box=dialog?.querySelector('[role=status]');if(box){box.textContent=value;box.dataset.tone=tone;}}
 function setBusy(value){busy=value;if(!dialog)return;dialog.querySelectorAll('[data-auth-operation]').forEach(b=>{b.disabled=busy;b.setAttribute('aria-busy',String(busy));});}
 async function done(own){if(own!==epoch||!dialog?.open)return;finished=true;stage='send';code='';email='';dialog.close();if(target)location.assign(target);else if(intent==='provider')location.assign(route('profile'));}
 async function operate(fn){if(busy)return;const own=epoch;setBusy(true);status();try{await fn(own);}catch(error){if(own===epoch&&dialog.open){status(error.status===429?text('limit'):error.status===503?text('unavailable'):error.code==='cancelled'?text('retry'):text('error'),'error');}}finally{if(own===epoch)setBusy(false);}}
 function render(focusName){
  if(!dialog)return;const active=dialog.querySelector(':focus')?.name;
  dialog.replaceChildren();const bar=node('div',undefined,'auth-top');
  const title=node('h2',text(intent==='provider'?'provider':intent==='register'?'register':'title'));title.id='auth-title';
  const close=node('button',text('cancel'),'auth-close');close.type='button';close.onclick=()=>dialog.close();
  const languages=node('select');languages.name='language';languages.setAttribute('aria-label',config().shell[language].language);
  for(const [lang,meta] of Object.entries(config().languages)){const option=node('option',meta.name);option.value=lang;languages.append(option);}languages.value=language;languages.onchange=()=>{const old=config().auth[language];language=languages.value;for(const [key,value] of Object.entries(old))if(feedback===value){feedback=text(key);break;}target=target.replace(/^\/(ru|en|me)(?=\/|$)/,'/'+language);render('language');};bar.append(languages,close);dialog.append(bar,title,node('p',text('notice'),'auth-notice'));
  const telegram=node('button',text('tg'),'btn btn-outline');telegram.type='button';telegram.dataset.authOperation='';telegram.onclick=()=>operate(async own=>{await window.VezdomAuth.telegram(language);await done(own);});dialog.append(telegram);
  const form=node('form',undefined,'auth-form');
  const addressLabel=node('label',text('email')),address=node('input');address.type='email';address.name='email';address.required=true;address.maxLength=180;address.autocomplete='email';address.value=email;address.readOnly=stage==='verify';address.oninput=()=>email=address.value;addressLabel.append(address);form.append(addressLabel);
  if(stage==='verify'){const label=node('label',text('code')),input=node('input');input.name='code';input.type='text';input.inputMode='numeric';input.pattern='[0-9]{6}';input.maxLength=6;input.minLength=6;input.autocomplete='one-time-code';input.required=true;input.value=code;input.oninput=()=>code=input.value;label.append(input);form.append(label);const change=node('button',text('change'),'btn-text');change.type='button';change.dataset.authOperation='';change.disabled=busy;change.onclick=()=>{stage='send';code='';status();render('email');};const resend=node('button',text('resend'),'btn-text');resend.type='button';resend.dataset.authOperation='';resend.onclick=()=>operate(async own=>{await window.VezdomAuth.emailCode(email);code='';if(own===epoch&&dialog.open){status(text('sent'),'success');render('code');}});form.append(change,resend);}
  const feedbackBox=node('p',feedback,'feedback');feedbackBox.setAttribute('role','status');feedbackBox.setAttribute('aria-live','polite');feedbackBox.dataset.tone=feedbackTone;form.append(feedbackBox);
  const submit=node('button',text(stage==='verify'?'verify':'send'),'btn');submit.type='submit';submit.dataset.authOperation='';form.append(submit);
  form.onsubmit=event=>{event.preventDefault();if(!form.reportValidity())return;operate(async own=>{if(stage==='send'){await window.VezdomAuth.emailCode(email);stage='verify';code='';if(own===epoch&&dialog.open){status(text('sent'),'success');render('code');}}else{await window.VezdomAuth.emailVerify(email,code);await done(own);}});};
  dialog.append(form);const privacy=node('a',text('privacy'));privacy.href=route('privacy');privacy.target='_blank';privacy.rel='noopener noreferrer';dialog.append(privacy);setBusy(busy);
  const name=focusName||active;if(name)dialog.querySelector('[name="'+name+'"]')?.focus();
 }
 function ensure(){if(dialog?.isConnected)return;dialog=node('dialog',undefined,'auth-dialog');dialog.id='auth-dialog';dialog.setAttribute('aria-labelledby','auth-title');document.body.append(dialog);dialog.addEventListener('close',()=>{viewport(false);++epoch;busy=false;if(!finished)window.VezdomAuth.abandon().catch(()=>{});opener?.isConnected&&opener.focus({preventScroll:true});});}
 function viewport(enabled){const view=window.visualViewport;if(!view)return;const fit=()=>{if(!dialog?.open)return;dialog.style.setProperty('--auth-height',Math.max(180,view.height-16)+'px');dialog.style.setProperty('--auth-bottom',Math.max(0,innerHeight-view.height-view.offsetTop)+'px');};if(enabled){view.addEventListener('resize',fit);view.addEventListener('scroll',fit);dialog.viewportCleanup=()=>{view.removeEventListener('resize',fit);view.removeEventListener('scroll',fit);};fit();}else dialog?.viewportCleanup?.();}
 async function open(options={}){
  if(dialog?.open)return;language=config().languages[options.language]?options.language:document.body.dataset.language||'ru';intent=['login','register','provider'].includes(options.intent)?options.intent:'login';target=destination(options.returnTo);opener=options.opener||document.activeElement;
  ensure();const own=++epoch;finished=false;busy=true;status();render();dialog.showModal();viewport(true);dialog.querySelector('[name="'+(stage==='verify'?'code':'email')+'"]')?.focus();
  try{const session=await window.VezdomAuth.session();if(own!==epoch)return;if(session.authenticated){finished=true;stage='send';code='';email='';dialog.close();if(target)location.assign(target);else if(intent==='provider')location.assign(route('profile'));return;}setBusy(false);}catch(error){if(own!==epoch)return;finished=true;dialog.close();throw error;}
 }
 document.addEventListener('click',event=>{if(event.defaultPrevented||event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;const link=event.target.closest('a[href]');if(!link||link.target||link.closest('.langs'))return;const url=new URL(link.href,location.href);if(url.origin!==location.origin||!/^\/(ru|en|me)\/sign-in\/?$/.test(url.pathname))return;
  if(!window.HTMLDialogElement||!window.VezdomAuth||!config()?.auth)return;
  event.preventDefault();open({language:url.pathname.split('/')[1],intent:url.searchParams.get('intent')||'login',returnTo:url.searchParams.get('return'),opener:link}).catch(()=>location.assign(link.href));
 });
 window.addEventListener('vezdom-session-change',()=>{if(!dialog?.open){email='';code='';stage='send';}});
 window.VezdomAuthUI={open,close(){dialog?.close();},get pending(){return busy;}};
})();
