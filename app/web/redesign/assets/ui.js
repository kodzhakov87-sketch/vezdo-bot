'use strict';
const form = document.querySelector('#request-form');
const field = form.elements;
const statusBox = document.querySelector('#form-status');
const submit = form.querySelector('[type=submit]');
const original = submit.textContent;
const lang = document.body.dataset.language || document.documentElement.lang;
const tr = (ru, en) => lang === 'ru' ? ru : en;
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
  field.category.value = link.dataset.category;
  field.category.dispatchEvent(new Event('change'));
  field.message.focus({preventScroll:true});
}));
const dock = document.querySelector('.dock');
const banner = document.querySelector('.cookies');
let nearForm = false;
const syncDock = () => { const keyboard=window.visualViewport && innerHeight-window.visualViewport.height>150; dock.hidden = nearForm || !banner.hidden || form.contains(document.activeElement) || keyboard; };
window.visualViewport?.addEventListener('resize',syncDock);
if ('IntersectionObserver' in window) new IntersectionObserver(([entry]) => {
  nearForm = entry.isIntersecting; syncDock();
}).observe(form);
form.addEventListener('focusin',syncDock);
form.addEventListener('focusout',() => setTimeout(syncDock));
let choice;
try {
  const saved = JSON.parse(localStorage.getItem('vezdom.cookies') || 'null');
  if (saved?.version === 2 && Date.now() - saved.date < 183 * 86400000) choice = saved.choice;
} catch {}
function consentScreen() {
  banner.hidden = Boolean(choice) || !live;
  window.vezdomAnalytics?.page({screen:document.body.dataset.screen,language:lang,property:'',public:live,consent:choice==='accept'});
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
  return form.reportValidity();
}
form.addEventListener('submit', async e => {
  e.preventDefault();
  if (busy || !checkFields()) return;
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
    feedback('success',result.demo?tr('Тестовая заявка сохранена на этом компьютере. Александр её не получит.','Test request saved on this computer. Alexander will not receive it.'):tr('Заявка принята. Александр свяжется с вами.','Request received. Alexander will contact you.'));
    if(!result.demo) window.vezdomAnalytics?.event('lead_sent',{kind:body.role==='partner'?'partner':body.category});
    form.reset();form.querySelector('details').open=false;photo.setCustomValidity('');lastPayload='';requestKey='';
  } catch(err) {
    feedback('error',err.status===429?tr('Слишком много попыток. Попробуйте позже или напишите Александру.','Too many attempts. Try later or message Alexander.'):tr('Отправку подтвердить не удалось. Данные остались в форме. Попробуйте ещё раз.','Delivery could not be confirmed. Your entries are still here. Try again.'));
  } finally {busy=false;submit.disabled=false;submit.textContent=original;form.removeAttribute('aria-busy');statusBox.scrollIntoView({block:'nearest'});}
});
const examples = {
  rental:tr('Если знаете даты, укажите срок аренды и число жильцов.','If known, add dates, rental duration and number of tenants.'),
  climate:tr('Укажите модель техники и что нужно сделать.','Include the appliance model and the service you need.'),
  staff:tr('Добавьте должность, график и условия.','Add the role, schedule and terms.'),
  documents:tr('Укажите вид документа и страну подачи.','Include the document type and filing country.'),
  'car-sale':tr('Укажите модель, год и город.','Include the model, year and town.')
};
function hint() {
  document.querySelector('#task-hint').textContent = field.role.value==='client' ? (examples[field.category.value] || '') : '';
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
}
form.addEventListener('focusin',()=>window.vezdomAnalytics?.event('form_start',{kind:field.role.value}),{once:true});
// Contact clicks are collected once by the existing analytics module.
