(() => {
'use strict';
const language=document.body.dataset.language||document.documentElement.lang,ru=language==='ru',demo=document.body.dataset.demo==='true';
const form=document.querySelector('#request-form'),status=document.querySelector('#form-status'),submit=form.querySelector('[type=submit]'),original=submit.textContent;
let consent=null,key=null,lastBody='',busy=false;
try{const saved=JSON.parse(localStorage.getItem('vezdom.cookies')||'null');if(saved?.version===2&&Date.now()-saved.date<183*86400000)consent=saved;}catch{}
const banner=document.querySelector('.cookies');
function analytics(){window.vezdomAnalytics?.page({screen:'home',language,property:'',public:!demo,consent:consent?.choice==='accept'});}
function saveConsent(choice){consent={choice,date:Date.now(),version:2};try{localStorage.setItem('vezdom.cookies',JSON.stringify(consent));}catch{}banner.hidden=true;analytics();}
banner.hidden=!!consent;document.querySelector('#cookie-accept').onclick=()=>saveConsent('accept');document.querySelector('#cookie-reject').onclick=()=>saveConsent('reject');document.querySelector('#cookie-settings').onclick=()=>{banner.hidden=false;};analytics();
if(demo)document.querySelector('.preview-note').hidden=false;
if('IntersectionObserver'in window)new IntersectionObserver(entries=>banner.classList.toggle('form-active',entries[0].isIntersecting),{threshold:0}).observe(form);
const privacy=document.querySelector('#privacy');document.querySelectorAll('[data-privacy]').forEach(button=>button.onclick=()=>privacy.showModal());privacy.querySelector('.dialog-close').onclick=()=>privacy.close();privacy.addEventListener('click',e=>{if(e.target===privacy&&e.offsetX<0)privacy.close();});
const hints={
 staff:ru?'Укажите должность, количество сотрудников, график, зарплатный диапазон и условия оформления.':'Include the role, headcount, schedule, salary range and employment arrangements.',
 'car-sale':ru?'Марка, модель, год, пробег, город и желаемая цена. Отдельно уточним площадки размещения и показы.':'Make, model, year, mileage, location and asking price. We will clarify listing platforms and viewings.',
 rental:ru?'Даты, срок аренды (посуточно, помесячно или на год), число жильцов, бюджет и важные условия.':'Dates, term (daily, monthly or yearly), number of occupants, budget and requirements.',
 documents:ru?'Укажите вид задачи и страну предполагаемой подачи. Личные документы передавать не нужно.':'Describe the task and proposed application country. Do not include personal documents.',
 climate:ru?'Количество кондиционеров, чистка или установка, модель и удобное время — если известно.':'Number of AC units, cleaning or installation, model and preferred time, if known.'};
function hint(){document.querySelector('#task-hint').textContent=hints[form.elements.category.value]||'';}
form.elements.category.addEventListener('change',hint);hint();
const managerDialog=document.querySelector('#manager-dialog');document.querySelectorAll('[data-manager]').forEach(button=>button.onclick=()=>managerDialog.showModal());managerDialog.querySelector('.dialog-close').onclick=()=>managerDialog.close();
function go(category,partner=false){form.elements.category.value=category;form.elements.role.value=partner?'partner':'client';hint();document.querySelector('#request').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});form.elements.message.focus({preventScroll:true});}
document.querySelectorAll('[data-client]').forEach(link=>link.addEventListener('click',()=>{form.elements.role.value='client';form.elements.category.value='other';hint();}));
document.querySelectorAll('[data-category]').forEach(button=>button.onclick=()=>go(button.dataset.category));document.querySelector('[data-partner]').onclick=()=>go('other',true);
const seen=new Set();if('IntersectionObserver'in window){const observer=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting&&!seen.has(entry.target.id)&&consent?.choice==='accept'){seen.add(entry.target.id);window.vezdomAnalytics?.event('section_view',{kind:entry.target.id});}},{threshold:.3});document.querySelectorAll('section[id]').forEach(section=>observer.observe(section));}
form.addEventListener('submit',async e=>{
 e.preventDefault();if(busy||!form.reportValidity())return;
 const body=Object.fromEntries(new FormData(form));body.consent=form.elements.consent.checked;body.language=language;body.attribution={};
 const params=new URLSearchParams(location.search);for(const k of ['utm_source','utm_medium','utm_campaign','utm_content'])if(params.has(k))body.attribution[k]=params.get(k).slice(0,150);
 const encoded=JSON.stringify(body);if(encoded!==lastBody){key=crypto.randomUUID();lastBody=encoded;}body.request_key=key;
 busy=true;submit.disabled=true;submit.textContent=ru?'Отправляем…':'Sending…';status.className='form-status';status.textContent='';
 try{
  const response=await fetch('/api/service-requests',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
  if(!response.ok){const err=new Error('submit');err.status=response.status;throw err;}
  const result=await response.json();
  status.textContent=result.demo?(ru?`Тестовая заявка ${result.id} сохранена локально. Менеджеру она не отправлена.`:`Preview request ${result.id} saved locally. No notification was sent.`):(ru?`Заявка ${result.id} принята. Менеджер свяжется с вами по указанному контакту, чтобы уточнить детали.`:`Request ${result.id} received. A manager will contact you to clarify the details.`);
  status.className='form-status success';window.vezdomAnalytics?.event('lead_sent',{kind:body.role==='partner'?'partner':body.category});form.reset();document.querySelector('.form-details').open=false;hint();key=null;lastBody='';
 }catch(err){status.className='form-status error';status.textContent=err.status===429?(ru?'Слишком много запросов. Попробуйте позже или напишите нам в WhatsApp.':'Too many requests. Please try later or contact us on WhatsApp.'):err.status===400?(ru?'Проверьте контакт: телефон, email или @Telegram, и опишите задачу подробнее (от 10 символов).':'Check your contact (phone, email or @Telegram) and describe your task in at least 10 characters.'):(ru?'Не удалось подтвердить отправку. Повторите попытку или напишите нам в WhatsApp.':'We could not confirm submission. Try again or contact us on WhatsApp.');}
 finally{if(status.textContent)status.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'nearest'});busy=false;submit.disabled=false;submit.textContent=original;}
});
})();
