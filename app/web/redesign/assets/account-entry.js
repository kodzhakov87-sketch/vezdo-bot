(() => {
 const button=document.querySelector('[data-account-telegram]');if(!button)return;
 button.addEventListener('click',async event=>{if(!window.VezdomAuth)return;event.preventDefault();if(button.getAttribute('aria-busy')==='true')return;button.setAttribute('aria-busy','true');
 try{await window.VezdomAuth.telegram(document.body.dataset.language);location.assign(button.dataset.return);}
 catch{document.querySelector('.account-feedback').textContent=({ru:'Вход не завершён. Можно повторить или войти по email.',en:'Sign-in was not completed. Retry or use email.',me:'Prijava nije završena. Pokušajte ponovo ili koristite email.'})[document.body.dataset.language];}
 finally{button.setAttribute('aria-busy','false');}});
})();
