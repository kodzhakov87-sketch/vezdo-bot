/* Pointer gestures work with touch and mouse; vertical scrolling stays native. */
const cardPhotos=new Map();
let galleryGesture=null, galleryClickUntil=0;
function galleryImage(img,url,hero=false){
  if(!img||!url)return;
  if(img.getAttribute?.('src')===safeImage(url))return;
  img.setAttribute('src',safeImage(url));
  if(url.startsWith('/media/')){
    img.srcset=`${url}?w=640 640w, ${url}?w=1280 1280w`;
    img.sizes=hero?'(max-width: 720px) 92vw, 600px':'(max-width: 720px) 92vw, 420px';
  }else{img.removeAttribute('srcset');img.removeAttribute('sizes');}

}
function setDetailPhoto(index){
  const p=properties.find(p=>p.id===state.property);if(!p?.images?.length)return;
  photoIndex=(index+p.images.length)%p.images.length;
  window.vezdomAnalytics?.event('photo_view',{property:p.id,photo:photoIndex+1});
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
  window.vezdomAnalytics?.event('photo_view',{property:p.id,photo:index+1});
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
  root.querySelectorAll('.listing .picture,.homehero .hero').forEach(area=>railFor(area));
}
root.addEventListener('click',e=>{
  if(performance.now()<galleryClickUntil&&e.target.closest('.picture,.hero')){e.preventDefault();e.stopImmediatePropagation();return;}
  const button=e.target.closest('[data-gallery-step]');if(button){e.preventDefault();e.stopImmediatePropagation();stepCard(button.closest('.listing'),Number(button.dataset.galleryStep));}
},true);
const galleryRails=new WeakMap();
function railFor(area){
  const card=area.closest('.listing'),p=properties.find(p=>p.id===(card?card.dataset.property:state.property));
  if(!p||p.images.length<2)return null;
  let r=galleryRails.get(area);if(r?.busy)return null;
  const index=card?(cardPhotos.get(p.id)||0):photoIndex;
  if(!r){
    const base=area.querySelector(card?'.property-photo img':':scope > img');
    const track=document.createElement('div');track.className='gallery-track';track.setAttribute('aria-hidden','true');
    const slides=[-1,0,1].map(offset=>{const img=document.createElement('img');img.draggable=false;img.style.left=`${offset*100}%`;track.append(img);return img;});
    area.append(track);r={base,track,slides};galleryRails.set(area,r);
  }
  r.card=card;r.index=index;r.p=p;
  r.slides.forEach((img,i)=>galleryImage(img,p.images[(index+i-1+p.images.length)%p.images.length],!card));
  return r;
}
function beginGallery(area,x,y,id,touch){
  const r=railFor(area);if(!r)return;
  galleryGesture={area,r,x,y,id,touch,dx:0,axis:null,time:performance.now()};
}
function moveGallery(g,x,y,e){
  const dx=x-g.x,dy=y-g.y;
  if(!g.axis&&Math.max(Math.abs(dx),Math.abs(dy))>8)g.axis=Math.abs(dx)>Math.abs(dy)*1.25?'x':'y';
  if(g.axis!=='x')return;
  if(e.cancelable)e.preventDefault();
  g.dx=Math.max(-g.area.clientWidth,Math.min(g.area.clientWidth,dx));
  g.r.track.style.visibility='visible';g.r.base.style.visibility='hidden';
  g.r.track.style.transform=`translate3d(${g.dx}px,0,0)`;
}
function finishGallery(g,cancel=false){
  if(!g||g.axis!=='x')return;
  galleryClickUntil=performance.now()+600;
  const width=g.area.clientWidth||300,elapsed=Math.max(1,performance.now()-g.time);
  const commit=!cancel&&(Math.abs(g.dx)>Math.min(80,width*.2)||(Math.abs(g.dx)>25&&Math.abs(g.dx)/elapsed>.45));
  const step=commit?(g.dx<0?1:-1):0,r=g.r;r.busy=true;
  const end=step?-step*width:0;
  const done=()=>{
    if(step){if(r.card)stepCard(r.card,step);else setDetailPhoto(photoIndex+step);}
    // Keep the destination slide visible until the underlying responsive image is decoded.
    const restore=()=>{r.base.style.visibility='';r.track.style.visibility='hidden';r.track.style.transform='';r.busy=false;};
    if(step&&r.base.decode)r.base.decode().then(restore,restore);else restore();
  };
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){r.track.style.transform=`translate3d(${end}px,0,0)`;done();return;}
  const animation=r.track.animate([{transform:`translate3d(${g.dx}px,0,0)`},{transform:`translate3d(${end}px,0,0)`}],{duration:commit?320:260,easing:commit?'cubic-bezier(.24,.68,.42,1)':'cubic-bezier(.18,.82,.28,1)',fill:'forwards'});
  animation.onfinish=()=>{r.track.style.transform=`translate3d(${end}px,0,0)`;animation.cancel();done();};
}
root.addEventListener('pointerdown',e=>{
  if(e.pointerType==='touch'||e.button!==0||e.target.closest('.heart,.photo-side,.photo-magnify,[data-gallery-step]'))return;
  const area=e.target.closest('.listing .picture,.homehero .hero');if(!area)return;
  beginGallery(area,e.clientX,e.clientY,e.pointerId,false);
  if(galleryGesture)area.setPointerCapture?.(e.pointerId);
});
root.addEventListener('pointermove',e=>{const g=galleryGesture;if(g&&!g.touch&&g.id===e.pointerId)moveGallery(g,e.clientX,e.clientY,e);});
root.addEventListener('pointerup',e=>{const g=galleryGesture;if(!g||g.touch||g.id!==e.pointerId)return;moveGallery(g,e.clientX,e.clientY,e);galleryGesture=null;finishGallery(g);});
root.addEventListener('pointercancel',()=>{if(galleryGesture&&!galleryGesture.touch){finishGallery(galleryGesture,true);galleryGesture=null;}});
new MutationObserver(prepareCardGalleries).observe(root,{childList:true,subtree:true});
prepareCardGalleries();
root.addEventListener('touchstart',e=>{
  if(e.touches.length!==1){finishGallery(galleryGesture,true);galleryGesture=null;return;}
  if(e.target.closest('.heart,.photo-side,.photo-magnify,[data-gallery-step]'))return;
  const area=e.target.closest('.listing .picture,.homehero .hero');if(!area)return;
  const t=e.touches[0];beginGallery(area,t.clientX,t.clientY,t.identifier,true);
},{passive:true});
root.addEventListener('touchmove',e=>{
  const g=galleryGesture;if(!g?.touch)return;
  if(e.touches.length!==1){finishGallery(g,true);galleryGesture=null;return;}
  const t=e.touches[0];moveGallery(g,t.clientX,t.clientY,e);
},{passive:false});
root.addEventListener('touchend',e=>{
  const g=galleryGesture;if(!g?.touch)return;galleryGesture=null;
  const t=Array.from(e.changedTouches).find(t=>t.identifier===g.id);
  if(t)moveGallery(g,t.clientX,t.clientY,e);finishGallery(g,!t);
},{passive:false});
root.addEventListener('touchcancel',()=>{finishGallery(galleryGesture,true);galleryGesture=null;},{passive:true});
