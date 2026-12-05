/* Shared responsive header; navigation stays with the page's router. */
window.VezdomHeader = {
  mount(language) {
    const bar=document.querySelector('header .bar'),links=bar?.querySelector('.langs');
    if(!bar||!links)return {setLanguage(){},dispose(){}};
    const copy={ru:{language:'Язык',requests:'Заявки'},en:{language:'Language',requests:'Requests'},me:{language:'Jezik',requests:'Zahtjevi'}};
    let label=bar.querySelector('.mobile-language');
    if(!label){
      label=document.createElement('label');label.className='mobile-language';
      const select=document.createElement('select');select.className='language-select';
      for(const lang of ['ru','en','me']){const option=document.createElement('option');option.value=lang;option.textContent=lang.toUpperCase();select.append(option);}
      label.append(select);links.after(label);
    }
    const select=label.querySelector('select');
    let account=bar.querySelector('.mobile-account');
    if(!document.body.dataset.mode&&!account){
      account=document.createElement('a');account.className='mobile-account';
      const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');
      const path=document.createElementNS(icon.namespaceURI,'path');path.setAttribute('d','M8 4h11v16H5V7h3V4Zm0 0v4H4m5 4h6m-6 4h6');icon.append(path);
      const title=document.createElement('span');account.append(icon,title);label.before(account);
    }
    function setLanguage(lang){
      language=lang;const words=copy[lang];select.value=lang;select.setAttribute('aria-label',words.language);
      if(account){account.href='/'+lang+'/requests';account.querySelector('span').textContent=words.requests;account.setAttribute('aria-label',lang==='ru'?'Мои заявки':lang==='me'?'Moji zahtjevi':'My requests');}
    }
    const change=()=>{if(select.value===language)return;const target=[...links.querySelectorAll('a')].find(a=>a.getAttribute('href')?.startsWith('/'+select.value+'/')||a.getAttribute('href')==='/'+select.value);if(target)target.click();};
    select.addEventListener('change',change);setLanguage(language);
    return {setLanguage,dispose(){select.removeEventListener('change',change);}};
  }
};
