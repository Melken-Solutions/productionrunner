(() => {
 const widget=document.getElementById('hot-alert-widget');if(!widget)return;
 const tv=widget.dataset.tv==='1',notice=document.getElementById('hot-notice'),items=document.getElementById('hot-items'),sound=document.getElementById('hot-sound');
 const station=new URL(location.href).searchParams.get('station');
 const key='pr-hot:'+widget.dataset.scope+':'+(station||'default')+':'+tv;
 let cursor=null,busy=false,context=null,allowed=false,timer=null,first=true;
 const dismissalKey='pr-hot-dismissed:'+widget.dataset.scope;
 const dismissed=new Set();try{JSON.parse(localStorage.getItem(dismissalKey)||'[]').filter(Number.isSafeInteger).forEach(id=>dismissed.add(id));}catch{}
 function remember(){try{localStorage.setItem(dismissalKey,JSON.stringify([...dismissed].slice(-2000)));}catch{}}
 function closeNotice(){for(const e of items.children)dismissed.add(Number(e.dataset.id));remember();notice.hidden=true;clearTimeout(timer);document.body.classList.remove('hot-pulse');}
 try{const saved=localStorage.getItem(key);if(saved!==null&&/^\d+$/.test(saved))cursor=Number(saved);}catch{}
 function text(tag,value){const e=document.createElement(tag);e.textContent=value;return e;}
 function chime(){if(!allowed||!context||context.state!=='running')return;const o=context.createOscillator(),v=context.createGain();o.connect(v);v.connect(context.destination);o.frequency.value=740;v.gain.setValueAtTime(.0001,context.currentTime);v.gain.exponentialRampToValueAtTime(.12,context.currentTime+.03);v.gain.exponentialRampToValueAtTime(.0001,context.currentTime+.5);o.start();o.stop(context.currentTime+.55);}
 sound.addEventListener('click',async()=>{try{context=context||new (window.AudioContext||window.webkitAudioContext)();if(context.state==='running'&&sound.dataset.enabled){await context.suspend();delete sound.dataset.enabled;sound.textContent='Enable alert sound';}else{await context.resume();sound.dataset.enabled='yes';sound.textContent='Mute alert sound';}}catch{sound.textContent='Sound unavailable — visual alerts remain on';}});
 document.getElementById('hot-dismiss').addEventListener('click',closeNotice);
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!notice.hidden)closeNotice();});
 window.addEventListener('storage',e=>{if(e.key!==dismissalKey)return;try{JSON.parse(e.newValue||'[]').filter(Number.isSafeInteger).forEach(id=>dismissed.add(id));for(const row of [...items.children])if(dismissed.has(Number(row.dataset.id)))row.remove();if(!items.children.length)notice.hidden=true;}catch{}});
 async function poll(){if(busy)return;busy=true;try{
  const url=new URL('/hot-alerts',location.origin);url.searchParams.set('tv',tv?'1':'0');if(station)url.searchParams.set('station',station);if(cursor!==null)url.searchParams.set('after',cursor);
  const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(10000)});if(!r.ok||r.redirected)throw Error('Connection unavailable');const data=await r.json();
  allowed=data.chime;sound.hidden=!allowed;
  // App navigation establishes a quiet baseline, including a newly selected station.
  // Only arrivals after that baseline may interrupt the operator.
  const fresh=data.alerts.filter(a=>cursor!==null&&a.id>cursor&&!dismissed.has(a.id));
  const visible=tv?data.alerts.filter(a=>!dismissed.has(a.id)):(first?[]:fresh);
  if(visible.length){items.replaceChildren();document.getElementById('hot-heading').textContent=`${visible.length} HOT ${visible.length===1?'job':'jobs'}`;
   for(const a of visible){const row=text('div','');row.dataset.id=a.id;row.append(text('strong',`HOT ${a.priority} · ${a.pn} · ${a.quantity} pieces`),text('p',`${a.ticket_id} · ${a.stations.map(s=>s.name).join(', ')||'Station not assigned'}`));
    if(!tv){const link=text('a','Open job');link.className='button';link.href='/shop-floor/work/'+encodeURIComponent(a.ticket_id);if(!document.body.classList.contains('shop-floor'))link.href='/tickets/'+encodeURIComponent(a.ticket_id);const ack=text('button','Acknowledge');ack.type='button';ack.addEventListener('click',async()=>{ack.disabled=true;try{const form=new URLSearchParams({csrf:widget.dataset.csrf});if(data.station)form.set('station',data.station);const reply=await fetch(`/hot-alerts/${a.id}/acknowledge`,{method:'POST',body:form});if(!reply.ok)throw Error();dismissed.add(a.id);remember();row.remove();if(!items.children.length)notice.hidden=true;document.getElementById('hot-feedback').textContent='Acknowledged — production has not been started.';}catch{ack.disabled=false;document.getElementById('hot-feedback').textContent='Not saved. Please try acknowledging again.';}});row.append(link,ack);}
    items.append(row);
   }notice.hidden=false;
   if(fresh.length&&!first){if(tv){document.body.classList.remove('hot-pulse');void document.body.offsetWidth;document.body.classList.add('hot-pulse');}chime();}
   clearTimeout(timer);timer=setTimeout(closeNotice,tv?12000:8000);
  }
  cursor=data.cursor;try{localStorage.setItem(key,String(cursor));}catch{}first=false;
 }catch{if(!notice.hidden)document.getElementById('hot-feedback').textContent='Alerts disconnected — check the live queue.';}finally{busy=false;}}
 poll();setInterval(poll,10000);window.addEventListener('online',poll);
})();
