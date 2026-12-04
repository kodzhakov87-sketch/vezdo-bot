function mountVezdomPage() {
const cleanups = [];
const motion=window.VezdomMotion?.mount();cleanups.push(()=>motion?.dispose());
'use strict';
const form = document.querySelector('#request-form');
const field = form.elements;
const statusBox = document.querySelector('#form-status');
const submit = form.querySelector('[type=submit]');
let original = submit.textContent;
let lang = document.body.dataset.language || document.documentElement.lang;
const header = window.VezdomHeader?.mount(lang);
cleanups.push(()=>header?.dispose());
const tr = (ru, en) => lang === 'ru' ? ru : lang === 'me' ? (window.vezdomLocale?.[en] || en) : en;
const live = location.origin === 'https://vezdom.com';
const local = ['localhost', '127.0.0.1'].includes(location.hostname) && (document.body.dataset.demo === 'true' || document.body.dataset.staging === 'true');
const photo = form.querySelector('[type=file]');
const photoEnabled = (live || local) && document.body.dataset.attachments === 'ready';
photo.closest('label').hidden = !photoEnabled;
const limitPhoto = () => {
  const f = photo.files[0];
  photo.setCustomValidity(f && (f.size > 5 * 1024 ** 2 || !['image/jpeg','image/png','image/webp'].includes(f.type))
    ? tr('Выберите JPG, PNG или WebP до 5 МБ.', 'Choose a JPG, PNG or WebP under 5 MB.') : '');
};
photo.addEventListener('change', limitPhoto);
document.querySelectorAll('[data-category]').forEach(link => link.addEventListener('click', () => {
  window.vezdomAnalytics?.event('service_open',{kind:link.dataset.category});
  const target=new URL(link.href,location.href);
  if(target.pathname!==location.pathname||target.hash!=='#request')return;
  field.category.value = link.dataset.category;
  field.category.dispatchEvent(new Event('change'));
  field.message.focus({preventScroll:true});
}));
const dock = document.querySelector('.dock');
const banner = document.querySelector('.cookies');
let nearForm = false;
const syncDock = () => { dock.hidden = nearForm || !banner.hidden; };
if ('IntersectionObserver' in window) {const observer=new IntersectionObserver(([entry]) => {
  nearForm = entry.isIntersecting; syncDock();
});observer.observe(form);cleanups.push(()=>observer.disconnect());}
let choice;
try {
  const saved = JSON.parse(localStorage.getItem('vezdom.cookies') || 'null');
  if (saved?.version === 2 && Date.now() - saved.date < 183 * 86400000) choice = saved.choice;
} catch {}
function consentScreen() {
  banner.hidden = Boolean(choice) || !live;
  window.vezdomAnalytics?.page({screen:document.body.dataset.screen,slug:document.body.dataset.serviceSlug,service:document.body.dataset.serviceCategory,language:lang,property:'',public:live,consent:choice==='accept'});
  syncDock();
}
function saveChoice(value) {
  choice = value;
  try {localStorage.setItem('vezdom.cookies', JSON.stringify({choice,date:Date.now(),version:2}));} catch {}
  consentScreen();
}
document.querySelector('#cookie-accept').onclick = () => saveChoice('accept');
document.querySelector('#cookie-reject').onclick = () => saveChoice('reject');
document.querySelector('#cookie-settings').onclick = () => {banner.hidden=false;syncDock();banner.querySelector('button').focus();};
consentScreen();
for (const [selector, id] of [['[data-manager]','manager-dialog'],['[data-privacy]','privacy']]) {
  const dialog = document.getElementById(id);
  document.querySelectorAll(selector).forEach(button => button.onclick = () => dialog.showModal());
  dialog.querySelector('.dialog-close').onclick = () => dialog.close();
}
let busy = false, lastPayload = '', requestKey = '';
let receivedId='';
function feedback(kind, msg) { statusBox.className = 'form-status '+kind; statusBox.textContent = msg; }
form.addEventListener('invalid', e => e.target.setAttribute('aria-invalid','true'), true);
form.addEventListener('input', e => {
  e.target.removeAttribute('aria-invalid');
  if (e.target === field.contact) field.contact.setCustomValidity('');
  if (e.target === field.message) field.message.setCustomValidity('');
});
function checkFields() {
  const contact = field.contact.value.trim();
  const valid = /^@[A-Za-z0-9_]{5,32}$/.test(contact) || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact) || (/^\+?[\d ()-]+$/.test(contact) && contact.replace(/\D/g,'').length >= 6);
  field.contact.setCustomValidity(valid?'':tr('Укажите телефон с кодом страны, email или @Telegram.','Enter a phone with country code, an email or @Telegram.'));
  field.message.setCustomValidity(field.message.value.trim().length>=10?'':tr('Опишите задачу хотя бы в 10 символах.','Describe your request in at least 10 characters.'));
  limitPhoto();
  for (const name of ['name','city']) field[name].setCustomValidity(field[name].value.trim() ? '' : tr('Заполните поле.','Complete this field.'));
  return [...form.elements].every(el=>!el.willValidate||el.validity.valid);
}
form.addEventListener('submit', async e => {
  e.preventDefault();
  if (busy || !checkFields()) {form.reportValidity();return;}
  if (!live && !local) {feedback('error',tr('Отправка доступна на vezdom.com и в тестовой среде VEZDOM.','Submit on vezdom.com or in the VEZDOM test environment.'));return;}
  const body = Object.fromEntries(new FormData(form));
  body.language=lang; body.consent=field.consent.checked; body.attribution={};
  const params=new URLSearchParams(location.search);
  for(const key of ['utm_source','utm_medium','utm_campaign','utm_content']) if(params.has(key)) body.attribution[key]=params.get(key).slice(0,150);
  const file = photoEnabled && photo.files[0];
  const signature=JSON.stringify([body,file && [file.name,file.size,file.lastModified]]);
  if (signature!==lastPayload) {requestKey=crypto.randomUUID();lastPayload=signature;}
  body.request_key=requestKey;
  let payload=JSON.stringify(body);
  const headers={};
  if(file) {payload=new FormData();payload.set('request',JSON.stringify(body));payload.set('photo',file);}
  else headers['Content-Type']='application/json';
  busy=true;submit.disabled=true;form.setAttribute('aria-busy','true');submit.textContent=tr('Отправляем…','Sending…');feedback('','');
  try {
    const response=await fetch(file?'/api/service-requests-with-photo':'/api/service-requests',{method:'POST',headers,body:payload,signal:AbortSignal.timeout(20000)});
    if(!response.ok) throw Object.assign(new Error(),{status:response.status});
    const result=await response.json();
    if(typeof result.id!=='string'||!result.id) throw new Error();
    feedback('success',result.demo?tr('Тестовая заявка сохранена на этом компьютере. Менеджеру она не отправлена.','Test request saved on this computer. It was not sent to a manager.'):tr('Заявка принята. Менеджер VEZDOM свяжется с вами по указанному контакту.','Request received. A VEZDOM manager will contact you using the details provided.'));
    receivedId=result.id;showReceipt();
    if(!result.demo) window.vezdomAnalytics?.event('lead_sent',{kind:body.role==='partner'?'partner':body.category});
    form.reset();form.querySelector('details').open=false;photo.setCustomValidity('');lastPayload='';requestKey='';
  } catch(err) {
    feedback('error',err.status===429?tr('Слишком много попыток. Попробуйте позже или свяжитесь с менеджером.','Too many attempts. Try later or contact a manager.'):tr('Отправку подтвердить не удалось. Данные остались в форме. Попробуйте ещё раз.','Delivery could not be confirmed. Your entries are still here. Try again.'));
  } finally {busy=false;syncSubmit();submit.textContent=original;form.removeAttribute('aria-busy');statusBox.scrollIntoView({block:'nearest'});}
});
const taskPrompts={"ru": {"home": "Что нужно отремонтировать или собрать? Опишите неисправность, объём работ и желаемый результат.", "climate": "Укажите тип и модель техники, количество кондиционеров и что нужно: чистка, установка или ремонт.", "cleaning": "Что нужно убрать или почистить? Укажите площадь, количество комнат или предметов мебели и состояние.", "documents": "С каким документом нужна помощь? Укажите страну подачи, вашу ситуацию и желаемый срок. Паспортные данные не отправляйте.", "rental": "Какое жильё ищете? Укажите даты, срок аренды, число жильцов, район и бюджет.", "auto": "Укажите марку, модель и год автомобиля, неисправность или нужную услугу.", "car-sale": "Какой автомобиль продаёте? Укажите марку, модель, год, пробег и какую помощь с объявлением ожидаете.", "moving": "Что и откуда нужно перевезти? Укажите пункты отправления и назначения, объём, этаж и наличие лифта.", "property-care": "Какая помощь с жильём нужна: проверка квартиры, ключи, подготовка к приезду или обслуживание? Укажите период.", "business": "Для какой задачи бизнеса нужен специалист? Опишите результат, объём и сроки.", "staff": "Кого ищете? Укажите должность, обязанности, график, условия оплаты и требования к опыту.", "other": "Опишите задачу, место и результат, который хотите получить."}, "en": {"home": "What needs repairing or assembling? Describe the issue, scope and expected result.", "climate": "Include the appliance type and model, number of AC units and whether you need cleaning, installation or repairs.", "cleaning": "What needs cleaning? Include the area, number of rooms or furniture items and their condition.", "documents": "Which document do you need help with? Include the filing country, your situation and deadline. Do not send passport details.", "rental": "What rental do you need? Include dates, duration, number of tenants, area and budget.", "auto": "Include the car make, model, year, problem or required service.", "car-sale": "Which car are you selling? Include make, model, year, mileage and the listing help you need.", "moving": "What needs moving and between which locations? Include the volume, floors and lift availability.", "property-care": "What property care do you need: a home check, keys, arrival preparation or maintenance? Include the period.", "business": "Which business task needs a specialist? Describe the result, scope and timing.", "staff": "Who are you hiring? Include the role, duties, schedule, pay terms and required experience.", "other": "Describe the task, location and outcome you need."}, "me": {"home": "Šta treba popraviti ili sastaviti? Opišite problem, obim radova i željeni rezultat.", "climate": "Navedite tip i model uređaja, broj klima-uređaja i da li je potrebno čišćenje, ugradnja ili popravka.", "cleaning": "Šta treba očistiti? Navedite površinu, broj soba ili komada namještaja i njihovo stanje.", "documents": "Za koji dokument vam treba pomoć? Navedite zemlju predaje, svoju situaciju i rok. Ne šaljite podatke iz pasoša.", "rental": "Kakav smještaj tražite? Navedite datume, trajanje najma, broj osoba, naselje i budžet.", "auto": "Navedite marku, model i godište automobila, kvar ili potrebnu uslugu.", "car-sale": "Koji automobil prodajete? Navedite marku, model, godište, kilometražu i kakva vam pomoć oko oglasa treba.", "moving": "Šta i odakle treba prevesti? Navedite polazište i odredište, količinu, sprat i da li postoji lift.", "property-care": "Kakva briga o nekretnini je potrebna: obilazak, ključevi, priprema za dolazak ili održavanje? Navedite period.", "business": "Za koji poslovni zadatak je potreban stručnjak? Opišite rezultat, obim i rokove.", "staff": "Koga zapošljavate? Navedite radno mjesto, obaveze, raspored, uslove plaćanja i potrebno iskustvo.", "other": "Opišite zadatak, lokaciju i željeni rezultat."}};
function hint(){
 const prompt=field.role.value==='client'?(taskPrompts[lang]?.[field.category.value]||taskPrompts[lang].other):tr('Опишите ваши услуги, опыт, район работы и условия сотрудничества.','Describe your services, experience, work area and partnership terms.');
 field.message.placeholder=prompt;document.querySelector('#task-hint').textContent=prompt;
}
hint(); field.category.addEventListener('change',hint);
form.addEventListener('reset',()=>queueMicrotask(hint));
if('IntersectionObserver' in window) {
  const seen=new Set();
  const observer=new IntersectionObserver(entries=>{
    for(const e of entries) if(e.isIntersecting && choice==='accept' && !seen.has(e.target.id)){
      seen.add(e.target.id);window.vezdomAnalytics?.event('section_view',{kind:e.target.id});
    }
  },{threshold:.25});
  document.querySelectorAll('section[id]').forEach(section=>observer.observe(section));
  cleanups.push(()=>observer.disconnect());
}
form.addEventListener('focusin',()=>window.vezdomAnalytics?.event('form_start',{kind:field.role.value}),{once:true});
// Contact clicks are collected once by the existing analytics module.

const completion = document.createElement('p');
completion.className='quiet form-completion';completion.id='form-completion';
completion.textContent=tr('Для отправки заполните обязательные поля и подтвердите согласие.','Complete the required fields and confirm your consent to send.');
submit.before(completion);submit.setAttribute('aria-describedby',completion.id);
function syncSubmit() {const valid=checkFields();submit.disabled=busy||!valid;completion.classList.toggle('is-clear',valid);const invalid=[field.contact,field.message].find(el=>el.value.trim()&&!el.validity.valid);completion.textContent=invalid?invalid.validationMessage:tr('Для отправки заполните обязательные поля и подтвердите согласие.','Complete the required fields and confirm your consent to send.');}
form.addEventListener('input',syncSubmit);form.addEventListener('change',syncSubmit);
form.addEventListener('reset',()=>queueMicrotask(syncSubmit));syncSubmit();
const selection=document.createElement('p');selection.className='quiet form-selection';submit.before(selection);
function selected(){selection.textContent=tr('Вы выбрали: ','You selected: ')+field.category.options[field.category.selectedIndex].textContent;}
field.category.addEventListener('change',selected);form.addEventListener('reset',()=>queueMicrotask(selected));selected();
const receipt=document.createElement('div');receipt.className='request-receipt';receipt.hidden=true;statusBox.after(receipt);
function showReceipt(){receipt.replaceChildren();receipt.hidden=!receivedId;if(!receivedId)return;const number=document.createElement('p');number.textContent=tr('Номер заявки: ','Request number: ')+receivedId;const link=document.createElement('a');link.className='btn';link.href='/'+lang+'/requests#request-'+encodeURIComponent(receivedId);link.textContent=tr('Следить за заявкой','Track your request');receipt.append(number,link);}
return {dispose(){cleanups.forEach(fn=>fn());},refresh(){hint();syncSubmit();selected();},translate(next,previous,current){const at=previous.indexOf(statusBox.textContent);if(at>=0)statusBox.textContent=current[at];lang=next;header?.setLanguage(next);original=submit.textContent;hint();syncSubmit();selected();showReceipt();consentScreen();}};
}
// Progressive navigation: every address still renders independently on the server.
(() => {
  const route = /^\/(ru|en|me)(\/partners|\/services\/[a-z0-9-]+)?\/?$/;
  const drafts = new Map();
  let page = mountVezdomPage(), pending = null, sequence = 0, renderedPath=location.pathname.replace(/\/$/,'');
  history.scrollRestoration = 'manual';
  const state = () => ({vezdom:true,x:scrollX,y:scrollY});
  history.replaceState(state(),'',location.href);
  function saveDraft() {
    const form=document.querySelector('#request-form'),values={};
    for(const el of form.elements) if(el.name && el.type!=='file') values[el.name]=el.type==='checkbox'?el.checked:el.value;
    drafts.set(form.elements.role.value,{values,path:location.pathname.replace(/^\/(ru|en|me)/,''),file:form.querySelector('[type=file]').files[0],open:form.querySelector('details').open});
  }
  function restoreDraft() {
    const form=document.querySelector('#request-form'),draft=drafts.get(form.elements.role.value);
    if(!draft)return;
    for(const [name,value] of Object.entries(draft.values)) {
      const el=form.elements.namedItem(name);if(!el)continue;
      if(name==='category'&&(document.body.dataset.serviceCategory||draft.path!==location.pathname.replace(/^\/(ru|en|me)/,'')))continue;
      if(el.type==='checkbox')el.checked=value;else el.value=value;
    }
    if(draft.file){const transfer=new DataTransfer();transfer.items.add(draft.file);form.querySelector('[type=file]').files=transfer.files;}
    form.querySelector('details').open=draft.open;
    form.elements.category.dispatchEvent(new Event('change'));page.refresh();
  }
  function position(url,restored,smooth=false) {
    const behavior=smooth&&!matchMedia('(prefers-reduced-motion: reduce)').matches?'smooth':'instant';
    const target=url.hash && document.getElementById(decodeURIComponent(url.hash.slice(1)));
    if(restored){window.scrollTo({left:restored.x||0,top:restored.y||0,behavior:'instant'});return;}
    if(target){target.scrollIntoView({behavior,block:'start'});target.focus({preventScroll:true});}
    else {window.scrollTo({top:0,left:0,behavior});document.querySelector('#main').focus({preventScroll:true});}
  }
  const catalogs=new Map();
  async function catalog(screen) {
    if(!catalogs.has(screen))catalogs.set(screen,fetch('/assets/i18n-'+screen+'.json?v=20261204-motion').then(r=>{if(!r.ok)throw Error('dictionary');return r.json();}).catch(error=>{catalogs.delete(screen);throw error;}));
    return catalogs.get(screen);
  }
  function updateHead(head) {
    document.title=head.title;
    document.querySelector('meta[name="description"]').content=head.description;
    for(const [property,content] of Object.entries(head.og))document.querySelector('meta[property="'+property+'"]').content=content;
    document.querySelector('link[rel=canonical]').href=head.canonical;
    for(const [lang,href] of Object.entries(head.alternates))document.querySelector('link[hreflang="'+lang+'"]').href=href;
    document.querySelector('script[type="application/ld+json"]').textContent=JSON.stringify(head.schema);
  }
  async function translatePage(url,{pop,restored}) {
    const language=url.pathname.split('/')[1],previous=document.body.dataset.language;
    const id=++sequence;pending?.abort();
    try {
      const data=await catalog(document.body.dataset.i18nCatalog||document.body.dataset.screen),copy=data[language];
      if(id!==sequence)return true;
      // Validate the dictionary before changing anything. User-entered values are never translated.
      const changes=Object.entries(copy.entries).map(([key,value])=>({el:document.querySelector('[data-i18n="'+key+'"]'),value}));
      if(changes.some(({el,value})=>!el||[...el.childNodes].filter(n=>n.nodeType===3&&n.textContent.trim()).length!==value.text.length))return false;
      const outgoing=state(),target=restored||outgoing;
      for(const {el,value} of changes) {
        const nodes=[...el.childNodes].filter(n=>n.nodeType===3&&n.textContent.trim());
        nodes.forEach((node,i)=>node.textContent=value.text[i]);
        for(const [attr,text] of Object.entries(value.attrs))if(text===null)el.removeAttribute(attr);else el.setAttribute(attr,text);
      }
      document.documentElement.lang=copy.head.htmlLang||language;document.body.dataset.language=language;
      document.body.dataset.navigation='translation';updateHead(copy.head);
      if(!pop){history.replaceState(outgoing,'',location.href);history.pushState({...target,vezdom:true},'',url);}
      renderedPath=url.pathname.replace(/\/$/,'');
      page.translate(language,data[previous].messages,copy.messages);
      window.scrollTo({left:target.x||0,top:target.y||0,behavior:'instant'});
      return true;
    }catch(error){return false;}
  }
  async function navigate(url,{pop=false,restored=null}={}) {
    if(document.querySelector('form[aria-busy=true]'))return;
    const current=renderedPath;
    const next=url.pathname.replace(/\/$/,'');
    if(current===next){
      ++sequence;pending?.abort();document.documentElement.classList.remove('navigating');
      if(!pop){history.replaceState(state(),'',location.href);history.pushState({vezdom:true},'',url);}
      position(url,restored,!pop);return;
    }
    if(current.replace(/^\/(ru|en|me)/,'')===next.replace(/^\/(ru|en|me)/,'') && await translatePage(url,{pop,restored}))return;
    const id=++sequence;pending?.abort();pending=new AbortController();
    document.documentElement.classList.add('navigating');
    try {
      const response=await fetch(url.pathname+url.search,{signal:pending.signal,headers:{'X-VEZDOM-Navigation':'1'}});
      if(!response.ok)throw Error('navigation');
      const doc=new DOMParser().parseFromString(await response.text(),'text/html');
      if(!doc.querySelector('#request-form'))throw Error('document');
      if(id!==sequence)return;
      const outgoing=state();saveDraft();page.dispose();
      // Only server-rendered page markup is inserted. User drafts are restored via value.
      const selectors=['title','meta[name="description"]','meta[property^="og:"]','link[rel="canonical"]','link[rel="alternate"]','script[type="application/ld+json"]'];
      for(const selector of selectors){document.head.querySelectorAll(selector).forEach(el=>el.remove());doc.head.querySelectorAll(selector).forEach(el=>document.head.append(document.importNode(el,true)));}
      document.documentElement.lang=doc.documentElement.lang;
      document.body.replaceWith(document.importNode(doc.body,true));document.body.dataset.navigation='client';
      if(!pop){history.replaceState(outgoing,'',location.href);history.pushState({vezdom:true},'',url);}
      renderedPath=next;
      page=mountVezdomPage();restoreDraft();position(url,restored);
    } catch(error) {
      if(error.name!=='AbortError')location.assign(url.href);
    } finally {if(id===sequence)document.documentElement.classList.remove('navigating');}
  }
  document.addEventListener('click',event=>{
    if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    const link=event.target.closest('a[href]');
    if(!link||link.target||link.hasAttribute('download'))return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||!route.test(url.pathname))return;
    event.preventDefault();
    if(link.closest('.langs')&&link.hasAttribute('aria-current')){++sequence;pending?.abort();document.documentElement.classList.remove('navigating');return;}
    if(link.closest('.langs')&&url.pathname!==location.pathname){
      // Language changes preserve the actual viewport, never an old anchor.
      url.hash='';url.search=location.search;
      navigate(url);
    } else navigate(url);
  });
  window.addEventListener('popstate',event=>navigate(new URL(location.href),{pop:true,restored:event.state}));
  // Store outgoing scroll positions without adding entries for ordinary scrolling.
  let scrollTimer;
  window.addEventListener('scroll',()=>{clearTimeout(scrollTimer);scrollTimer=setTimeout(()=>history.replaceState(state(),'',location.href),120);},{passive:true});
})();
