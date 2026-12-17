(() => {
 const version=document.body.dataset.deviceVersion,url=new URL(document.body.dataset.feed,location.href);
 url.searchParams.set('tz',Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC');if(version)url.searchParams.set('seen_version',version);
 const status=document.getElementById('freshness');let success=0,updated='';
 document.getElementById('fullscreen').addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{status.textContent='Use the browser’s full-screen control.';}});
 const fmt=new Intl.NumberFormat();
 async function refresh(){const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
 try{const response=await fetch(url,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
 if(response.redirected||response.status===401||response.status===403){document.getElementById('metric-periods').replaceChildren();location.replace(version?'/tv/setup':'/login');return;}
 if(!response.ok)throw Error();const data=await response.json();
 if(data.redirect || (version&&data.device&&String(data.device.version)!==version)){location.replace('/tv/board');return;}
 if(!Array.isArray(data.periods)||!data.periods.length||data.periods.length>5||!Array.isArray(data.columns)||!data.columns.length||data.columns.length>4)throw Error();
 const headings=[document.createElement('th')];headings[0].scope='col';headings[0].textContent='Period';
 for(const col of data.columns){const th=document.createElement('th');th.scope='col';th.textContent=col.label;headings.push(th);}
 const rows=data.periods.map(p=>{const row=document.createElement('tr'),label=document.createElement('th');label.scope='row';label.textContent=p.label;const dates=document.createElement('small');dates.textContent=p.start+' – '+p.end;label.append(dates);row.append(label);
 for(const {key} of data.columns){if(!Number.isSafeInteger(p[key])||p[key]<0)throw Error();const cell=document.createElement('td');cell.textContent=fmt.format(p[key]);row.append(cell);}return row;});
 const milestone=document.getElementById('best-week'),record=data.best_week;
 milestone.hidden=!record;
 if(record){
   if(record.quantity!==null&&(!Number.isSafeInteger(record.quantity)||record.quantity<0))throw Error();
   milestone.textContent=record.quantity===null?'Our best week · '+record.label+' · Waiting for a completed week with recorded results':(record.new_record?'🏆 New weekly record! ':'🏆 Our best week: ')+fmt.format(record.quantity)+' pieces · '+record.label+' · '+record.start+' – '+record.end+(record.new_record?' · This week so far':'');
 }
 document.getElementById('metric-headings').replaceChildren(...headings);
 document.getElementById('metric-definitions').textContent='Pieces · Stock receipts are not shipments. Produced pieces may later enter stock. Total shipped includes both shipment categories.';
 document.body.classList.toggle('four-metrics',data.columns.length===4);
 document.getElementById('metric-periods').replaceChildren(...rows);success=performance.now();updated=new Date(data.generated_at).toLocaleTimeString();document.body.classList.remove('stale');status.textContent='LIVE · Updated '+updated+' · Refreshes every 15 seconds';
 document.getElementById('period-note').textContent='Weeks start Monday · Current periods are totals so far · '+data.timezone;
 }catch{document.body.classList.add('stale');status.textContent=success?'RECONNECTING · Last updated '+updated+' · Showing saved results':'Results unavailable · Retrying automatically';}
 finally{clearTimeout(timeout);setTimeout(refresh,15000);}}
 setInterval(()=>{if(success&&performance.now()-success>45000){document.body.classList.add('stale');status.textContent='STALE · Last updated '+updated+' · Reconnecting';}},1000);
 refresh();
})();
