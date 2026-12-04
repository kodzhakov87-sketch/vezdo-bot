/* Original progressive motion inspired by the supplied reference. No scroll interception. */
window.VezdomMotion={mount(){
 const cleanups=[],reduced=matchMedia('(prefers-reduced-motion: reduce)'),hover=matchMedia('(hover:hover) and (pointer:fine)');
 const targets=[...document.querySelectorAll('.hero>div,.hero figure,#how h2,#how .steps li,#services h2,#services .tile,#about>div,#about aside,.service-summary,.service-scope>div,.service-nav a')];
 let observer;
 const revealAll=()=>{for(const el of targets)el.classList.remove('reveal-pending');observer?.disconnect();};
 if(!reduced.matches&&'IntersectionObserver' in window){
  observer=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){entry.target.classList.remove('reveal-pending');observer.unobserve(entry.target);}},{threshold:.08,rootMargin:'0px 0px -24px 0px'});
  for(const [index,el] of targets.entries()){el.classList.add('reveal-item');el.style.setProperty('--reveal-delay',(el.matches('.tile,.service-nav a')?index%3*55:0)+'ms');if(el.getBoundingClientRect().top>innerHeight*.8)el.classList.add('reveal-pending');observer.observe(el);}
  cleanups.push(revealAll);
 }
 const preference=()=>{if(reduced.matches)revealAll();};reduced.addEventListener('change',preference);cleanups.push(()=>reduced.removeEventListener('change',preference));
 for(const figure of document.querySelectorAll('.hero figure')){
  let frame=0,x=0,y=0;
  const reset=()=>{cancelAnimationFrame(frame);frame=0;figure.style.setProperty('--image-x','0px');figure.style.setProperty('--image-y','0px');figure.classList.remove('image-engaged');};
  const move=event=>{if(!hover.matches||reduced.matches)return;const r=figure.getBoundingClientRect();x=((event.clientX-r.left)/r.width-.5)*12;y=((event.clientY-r.top)/r.height-.5)*12;if(!frame)frame=requestAnimationFrame(()=>{frame=0;figure.style.setProperty('--image-x',x.toFixed(2)+'px');figure.style.setProperty('--image-y',y.toFixed(2)+'px');figure.classList.add('image-engaged');});};
  figure.addEventListener('pointermove',move);figure.addEventListener('pointerleave',reset);cleanups.push(()=>{figure.removeEventListener('pointermove',move);figure.removeEventListener('pointerleave',reset);reset();});
 }
 const top=document.querySelector('[data-back-top]');
 if(top){let ticking=false;const update=()=>{ticking=false;top.hidden=scrollY<600;};const scroll=()=>{if(!ticking){ticking=true;requestAnimationFrame(update);}};const click=()=>{window.scrollTo({top:0,left:0,behavior:reduced.matches?'instant':'smooth'});document.querySelector('.brand')?.focus({preventScroll:true});};top.addEventListener('click',click);window.addEventListener('scroll',scroll,{passive:true});update();cleanups.push(()=>{top.removeEventListener('click',click);window.removeEventListener('scroll',scroll);});}
 return {dispose(){cleanups.forEach(fn=>fn());}};
}};
