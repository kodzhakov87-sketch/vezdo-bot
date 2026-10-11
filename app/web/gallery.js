/* Pointer gestures work with touch and mouse; vertical scrolling stays native. */
const cardPhotos=new Map();
let galleryGesture=null, galleryClickUntil=0;
function galleryImage(img,url,hero=false){
  if(!img||!url)return;
  img.setAttribute('src',safeImage(url));
  if(url.startsWith('/media/')){
    img.srcset=`${url}?w=640 640w, ${url}?w=1280 1280w`;
    img.sizes=hero?'(max-width: 720px) 92vw, 600px':'(max-width: 720px) 92vw, 420px';
  }else{img.removeAttribute('srcset');img.removeAttribute('sizes');}
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches)img.animate([{opacity:.6},{opacity:1}],{duration:220,easing:'ease-out'});
}
function setDetailPhoto(index){
  const p=properties.find(p=>p.id===state.property);if(!p?.images?.length)return;
  photoIndex=(index+p.images.length)%p.images.length;
  const target=propertyDialog.open?propertyDialog:main;
  galleryImage(target.querySelector('.hero>img'),p.images[photoIndex],true);
  const count=target.querySelector('.photo-counter');if(count)count.textContent=`${photoIndex+1} / ${p.images.length}`;
  const thumbs=target.querySelectorAll('.photo-gallery button');
  thumbs.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===photoIndex)));
  const selected=thumbs[photoIndex],strip=target.querySelector('.photo-gallery');
  if(selected&&strip)strip.scrollTo({left:Math.max(0,selected.offsetLeft-strip.offsetLeft-(strip.clientWidth-selected.offsetWidth)/2),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
function stepCard(card,step){
  const p=properties.find(p=>p.id===card.dataset.property);if(!p?.images?.length)return;
  const index=((cardPhotos.get(p.id)||0)+step+p.images.length)%p.images.length;cardPhotos.set(p.id,index);
  galleryImage(card.querySelector('.property-photo img'),p.images[index]);
  const counter=card.querySelector('.card-photo-counter');if(counter)counter.textContent=`${index+1} / ${p.images.length}`;
}
function prepareCardGalleries(){
  root.querySelectorAll('.listing[data-property] .picture:not([data-swipe-ready])').forEach(picture=>{
    picture.dataset.swipeReady='true';
    const card=picture.closest('.listing'),p=properties.find(p=>p.id===card.dataset.property);
    if(!p||p.images.length<2)return;
    const index=cardPhotos.get(p.id)||0;
    if(index)galleryImage(picture.querySelector('img'),p.images[index]);
    for(const [step,label,glyph] of [[-1,uiWord(0),'‹'],[1,uiWord(1),'›']]){
      const b=document.createElement('button');b.type='button';b.className=`card-photo-arrow ${step<0?'previous':'next'}`;b.dataset.galleryStep=step;b.setAttribute('aria-label',label);b.textContent=glyph;picture.append(b);
    }
    const count=document.createElement('span');count.className='card-photo-counter';count.setAttribute('aria-live','polite');count.textContent=`${index+1} / ${p.images.length}`;picture.append(count);
  });
}
root.addEventListener('click',e=>{
  if(performance.now()<galleryClickUntil&&e.target.closest('.picture,.hero')){e.preventDefault();e.stopImmediatePropagation();return;}
  const button=e.target.closest('[data-gallery-step]');if(button){e.preventDefault();e.stopImmediatePropagation();stepCard(button.closest('.listing'),Number(button.dataset.galleryStep));}
},true);
root.addEventListener('pointerdown',e=>{
  if(e.pointerType==='touch'||e.button!==0||e.target.closest('.heart,.photo-side,.photo-magnify,[data-gallery-step]'))return;
  const area=e.target.closest('.listing .picture,.homehero .hero');if(!area)return;
  galleryGesture={area,x:e.clientX,y:e.clientY,id:e.pointerId};
});
root.addEventListener('pointermove',e=>{
  if(!galleryGesture||e.pointerId!==galleryGesture.id)return;
  const dx=e.clientX-galleryGesture.x,dy=e.clientY-galleryGesture.y;
  if(Math.abs(dx)>Math.abs(dy)*1.5&&Math.abs(dx)>12)e.preventDefault();
});
root.addEventListener('pointerup',e=>{
  const g=galleryGesture;if(g?.touch)return;galleryGesture=null;if(!g||g.touch||g.id!==e.pointerId)return;
  const dx=e.clientX-g.x,dy=e.clientY-g.y;
  if(Math.abs(dx)<40||Math.abs(dx)<Math.abs(dy)*1.5)return;
  galleryClickUntil=performance.now()+600;
  const card=g.area.closest('.listing');if(card)stepCard(card,dx<0?1:-1);else setDetailPhoto(photoIndex+(dx<0?1:-1));
});
root.addEventListener('pointercancel',()=>{if(!galleryGesture?.touch)galleryGesture=null;});
new MutationObserver(prepareCardGalleries).observe(root,{childList:true,subtree:true});
prepareCardGalleries();

root.addEventListener('touchstart',e=>{
  if(e.touches.length!==1||e.target.closest('.heart,.photo-side,.photo-magnify,[data-gallery-step]')){galleryGesture=null;return;}
  const area=e.target.closest('.listing .picture,.homehero .hero');if(!area)return;
  const touch=e.touches[0];galleryGesture={area,x:touch.clientX,y:touch.clientY,id:touch.identifier,touch:true};
},{passive:true});
root.addEventListener('touchmove',e=>{
  const g=galleryGesture;if(!g?.touch)return;
  if(e.touches.length!==1){galleryGesture=null;return;}
  const touch=e.touches[0],dx=touch.clientX-g.x,dy=touch.clientY-g.y;
  if(Math.abs(dx)>12&&Math.abs(dx)>Math.abs(dy)*1.5&&e.cancelable)e.preventDefault();
},{passive:false});
root.addEventListener('touchend',e=>{
  const g=galleryGesture;if(!g?.touch)return;galleryGesture=null;
  const touch=Array.from(e.changedTouches).find(t=>t.identifier===g.id);if(!touch)return;
  const dx=touch.clientX-g.x,dy=touch.clientY-g.y;
  if(Math.abs(dx)<35||Math.abs(dx)<Math.abs(dy)*1.5)return;
  galleryClickUntil=performance.now()+600;
  if(e.cancelable)e.preventDefault();
  const card=g.area.closest('.listing');if(card)stepCard(card,dx<0?1:-1);else setDetailPhoto(photoIndex+(dx<0?1:-1));
},{passive:false});
root.addEventListener('touchcancel',()=>galleryGesture=null,{passive:true});
