"use strict";
let snapshot=null,lastSuccess=0,page=0,loading=false,settings=JSON.parse(document.getElementById('initial-settings').textContent),nextPage=performance.now()+20000,signature='';
const deviceVersion=document.body.dataset.deviceVersion;
const feedURL=new URL(document.body.dataset.feed,location.href);if(deviceVersion)feedURL.searchParams.set('seen_version',deviceVersion);
const freshness=document.getElementById('freshness');
function text(tag,content,cls){const el=document.createElement(tag);el.textContent=content;if(cls)el.className=cls;return el;}
function progressText(p){
 if(!p||!p.consistent)return 'Quantity progress needs review in the traveler.';
 const labels={shipped:'shipped',packed:'packed',accepted:'accepted / to pack',inspection:'awaiting inspection',held:'held',underway:'underway',not_started:'not started'};
 return `${p.ordered} ordered · `+Object.entries(labels).filter(([key])=>p[key]>0).map(([key,label])=>`${p[key]} ${label}`).join(' · ');
}
function card(row){
 const el=text('article','',row.held?'tv-row held':'tv-row');el.dataset.ticket=row.ticket_id;
 el.append(text('h3',`${row.hot!==null?'▲ HOT '+row.hot+' · ':''}${row.pn} · Rev ${row.revision}${row.variant&&!row.finish_attention?' · '+row.variant.label:''}${row.part_type?' · '+(row.part_type==='custom'?'Custom':'Standard'):''}`,row.hot!==null?'hot':''));
 if(row.variant&&row.finish_attention)el.append(text('div','FINISH: '+row.variant.label,'tv-finish-attention'));
 const ref=text('small',`${row.ticket_id}${row.source_reference?' · '+row.source_reference:''}${row.destination&&row.destination!==row.source_reference?' · To: '+row.destination:''}`,'tv-reference');ref.title=ref.textContent;el.append(ref);
 if(row.pack_together)el.append(text('small','Pack together · '+row.pack_together,'tv-reference'));
 const details=text('div','','tv-details'),work=text('div','','tv-work'),quantity=text('div','','tv-quantity'),schedule=text('div','','tv-schedule');
 work.append(text('p',row.whole_shop?(row.floor_operation||row.operation||'Production'):(row.operation||'Production')));
 if(settings.layout==='activity'||row.activity==='working'||row.activity==='paused')work.append(text('p',row.activity==='working'?'● Working now':row.activity==='paused'?'Ⅱ Paused':'Up next / waiting','activity '+(row.activity||'waiting')));
 if(settings.show_operator&&(row.active_operators?.length||row.operator))work.append(text('small',row.active_operators?.length?`Operator: ${row.active_operators.join(', ')}`:`Assigned: ${row.operator}`));
 const counts={Ready:Math.max(0,(row.ready||0)-(row.running||0)-(row.paused||0)),Running:row.running,Paused:row.paused,Setup:row.setup,Inspection:row.inspection,Held:row.held,Upcoming:Math.max(0,(row.upcoming||0)-(row.setup||0)-(row.blocked||0)),Blocked:row.blocked,'Not released':row.planning};
 if(!row.whole_shop||!settings.show_progress||!row.progress||row.planning)quantity.append(text('p',Object.entries(counts).filter(([,v])=>v>0).map(([k,v])=>`${k}: ${v}`).join(' · ')||`${row.accepted} accepted`,'counts'));
 if(settings.show_progress&&row.progress)quantity.append(text('p',progressText(row.progress),'job-progress'));
 if(settings.show_start&&row.planned_day)schedule.append(text('p',`Start ${row.planned_day}`));
 if(row.shipment&&!row.shipment.met)schedule.append(text('p',`Ship ${row.shipment.remaining} more by ${row.shipment.ship_date}`));else if(row.due)schedule.append(text('p',`Due ${row.due}`));
 if(row.whole_shop&&row.outside_quantity)work.append(text('small',`${row.outside_quantity} pieces at vendor — see strip below`));
 details.append(work);if(quantity.childElementCount)details.append(quantity);if(schedule.childElementCount)details.append(schedule);el.append(details);return el;
}
function pages(rows,container){
 const measure=document.createElement('div');measure.className='measure';measure.style.width=container.clientWidth+'px';document.body.append(measure);
 const height=container.clientHeight,result=[];let chunk=[],used=0;
 for(const row of rows){const el=card(row);measure.replaceChildren(el);const h=el.getBoundingClientRect().height;
  if(chunk.length&&(used+12+h>height||chunk.length>=settings.cards)){result.push(chunk);chunk=[];used=0;}
  chunk.push(row);used+=(used?12:0)+h;
 }
 if(chunk.length)result.push(chunk);measure.remove();return result.length?result:[[]];
}
function lane(id,rows,label){const el=document.getElementById(id);el.replaceChildren(...rows.map(card));if(!rows.length)el.append(text('p',snapshot.outside?.length&&snapshot.rows.every(r=>r.whole_shop&&r.outside_only)?'All remaining work is at outside vendors. See the strip below.':'No pending work.','empty'));document.getElementById(id+'-page').textContent=label;}
function render(forceSingle=false){if(!snapshot)return;
 document.body.dataset.text=settings.text_size;
 const portrait=settings.orientation==='portrait'||(settings.orientation==='auto'&&innerHeight>innerWidth);
 const single=forceSingle===true||settings.layout==='single'||portrait||innerWidth<700;
 const board=document.getElementById('board');board.classList.toggle('single',single);document.getElementById('right-lane').hidden=single;
 const s=snapshot.summary;document.getElementById('summary').replaceChildren(...[['Jobs',s.jobs],['HOT',s.hot],['Due / overdue (UTC)',s.due],['Held',s.held],['Awaiting pack / ship',s.shipping]].map(([label,value])=>text('span',`${label}: ${value}`,label==='HOT'?'hot':'')));
 const vendors=snapshot.outside||[],strip=document.getElementById('outside-strip');
 if(strip){strip.hidden=!vendors.length;const jobs=new Set(vendors.map(v=>v.ticket_id)),late=new Set(vendors.filter(v=>v.overdue).map(v=>v.ticket_id));document.getElementById('outside-summary').textContent=`At outside vendors · ${jobs.size} jobs · ${vendors.reduce((n,v)=>n+v.quantity,0)} pieces · ${late.size} overdue`;strip.classList.toggle('overdue',late.size>0);const current=document.getElementById('outside-current');current.replaceChildren();if(vendors.length){const v=vendors[page%vendors.length];current.append(text('span',`${v.hot!==null?'▲ HOT '+v.hot+' · ':''}${v.ticket_id} · ${v.pn}${v.source_reference?' · '+v.source_reference:''}`,v.hot!==null?'hot':''),text('span',`${v.quantity} pieces · ${v.vendor} · ${v.service} · Return ${v.due_date||'not specified'}${v.overdue?' · OVERDUE':''}`));}}
 const original=snapshot.rows.filter(r=>!r.whole_shop||!r.outside_only),hot=original.filter(r=>r.hot!==null),normal=original.filter(r=>r.hot===null);
 const pinned=document.getElementById('pinned-job'),urgent=settings.pin_hot?hot[0]:null;pinned.hidden=!urgent;
 pinned.replaceChildren();if(urgent){pinned.append(text('strong',`PINNED · HOT ${urgent.hot} · ${urgent.pn} · ${urgent.ticket_id}${urgent.source_reference?' · '+urgent.source_reference:''}`));pinned.append(text('span',`${urgent.due?'Required '+urgent.due+' · ':''}${urgent.held?'HELD · ':''}${urgent.progress?.consistent?urgent.progress.shipped+' / '+urgent.quantity+' shipped':urgent.quantity+' ordered'}`));}
 const active=original.filter(r=>r.activity==='working'||r.activity==='paused'),waiting=original.filter(r=>r.activity!=='working'&&r.activity!=='paused');
 const activity=settings.layout==='activity',rows=activity?[...active,...waiting]:original;
 const split=!single&&(activity||(settings.layout==='priority'&&hot.length&&normal.length));
 document.getElementById('left-title').textContent=activity?(single?'Working now first · Up next / waiting':'Working now / paused'):split?'▲ HOT jobs':'Production queue';document.getElementById('right-title').textContent=activity?'Up next / waiting':split?'Normal production':'Production queue — continued';
 if(split){for(const [id,list] of activity?[['left',active],['right',waiting]]:[['left',hot],['right',normal]]){const groups=pages(list,document.getElementById(id)),n=page%groups.length;lane(id,groups[n],`${list.length} entries · Page ${n+1} of ${groups.length}`);if(activity&&!list.length)document.getElementById(id).replaceChildren(text('p',id==='left'?'No open work sessions recorded.':'No other queued work.','empty'));}}
 else{const groups=pages(rows,document.getElementById('left')),count=single?1:2,total=Math.ceil(groups.length/count),n=page%total;lane('left',groups[n*count],`${rows.length} entries · Page ${n+1} of ${total}${single?'':' · read left, then right'}`);if(!single)lane('right',groups[n*count+1]||[],`Page ${n+1} of ${total}`);}
 const clipped=[...document.querySelectorAll('.cards .tv-row')].some(el=>el.getBoundingClientRect().bottom>el.parentElement.getBoundingClientRect().bottom+1);
 if(clipped&&!single){render(true);return;}
 if(clipped){document.getElementById('left').replaceChildren(text('p','This window is too short for the selected text and details. Use full screen, hide optional fields, or choose a smaller text preset.','empty'));}
 if(forceSingle===true)document.getElementById('left-page').textContent+=' · One column to preserve readability';
 document.getElementById('rotation').textContent=`Next page in ${Math.max(0,Math.ceil((nextPage-performance.now())/1000))}s`;
 if(!snapshot.active&&!freshness.textContent.includes('STATION INACTIVE'))freshness.textContent+=' · STATION INACTIVE';
}
function stale(message){freshness.className='stale';freshness.textContent=message+(snapshot?` Last update: ${new Date(snapshot.generated_at).toLocaleTimeString()}.`:' No data available.');}
async function refresh(){if(loading)return;loading=true;const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
 try{const response=await fetch(feedURL,{cache:'no-store',credentials:'same-origin',signal:controller.signal});if(deviceVersion&&(response.redirected||response.status===403||response.status===401)){document.getElementById('board').replaceChildren();location.replace('/tv/setup');return;}if(!response.ok||response.redirected)throw Error();const data=await response.json();if(deviceVersion&&data.device&&String(data.device.version)!==deviceVersion){location.replace('/tv/board');return;}if(!Array.isArray(data.rows)||!data.settings||!data.summary)throw Error();snapshot=data;lastSuccess=performance.now();settings=data.settings;const next=JSON.stringify(settings);if(next!==signature){signature=next;page=0;nextPage=performance.now()+settings.seconds*1000;}freshness.className='';freshness.textContent=`LIVE · Updated ${new Date(data.generated_at).toLocaleTimeString()} · Refreshes every 15 seconds`;render();}
 catch(e){stale('NOT LIVE — connection or sign-in needs attention. Do not rely on displayed status.');}finally{clearTimeout(timer);loading=false;}}
setInterval(()=>{const now=performance.now();if(snapshot&&now>=nextPage){page++;nextPage=now+settings.seconds*1000;render();}document.getElementById('rotation').textContent=`Next page in ${Math.max(0,Math.ceil((nextPage-now)/1000))}s`;if(lastSuccess&&now-lastSuccess>30000)stale('STALE — do not rely on displayed status.');},1000);
setInterval(refresh,15000);window.addEventListener('resize',render);document.fonts.ready.then(render);window.addEventListener('online',refresh);window.addEventListener('offline',()=>stale('OFFLINE — do not rely on displayed status.'));
document.getElementById('fullscreen').addEventListener('click',()=>document.documentElement.requestFullscreen?.().catch(()=>{}));refresh();
