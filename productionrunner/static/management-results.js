(() => {
  const form=document.getElementById('mr-filters'),content=document.getElementById('mr-content'),status=document.getElementById('mr-live'),auto=document.getElementById('mr-auto');
  let busy=false,dirty=false,failed=false,last=Date.parse(content.dataset.generated);
  const query=new URLSearchParams(location.search);
  if(!query.has('tz')){
    const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
    if(zone&&zone!==form.elements.tz.value){query.set('tz',zone);location.replace(location.pathname+'?'+query);return;}
  }
  function state(){
    const stale=failed||Date.now()-last>90000;
    if(dirty){status.setAttribute('data-stale','');status.textContent='Filters changed — Apply filters to update results';return;}
    status.toggleAttribute('data-stale',stale);
    status.textContent=stale?'Not current — last update '+new Date(last).toLocaleTimeString(): (auto.checked?'Live snapshot':'Auto-update paused')+' · '+new Date(last).toLocaleTimeString();
  }
  form.addEventListener('input',()=>{dirty=true;});
  form.addEventListener('change',()=>{dirty=true;});
  async function refresh(){
    if(busy||document.hidden||dirty)return;
    busy=true;
    try{
      const params=new URLSearchParams(location.search);params.delete('format');
      const response=await fetch(content.dataset.feed+'?'+params,{cache:'no-store',signal:AbortSignal.timeout(20000),headers:{Accept:'application/json'}});
      if(!response.ok||response.redirected)throw new Error('Unavailable');
      const data=await response.json();
      const opened=[...content.querySelectorAll('details[open]')].map(x=>x.id);
      // Server-rendered, escaped report HTML. Keep expanded sections and scroll position.
      if(content.contains(document.activeElement))return;
      const scroll=window.scrollY;content.innerHTML=data.html;
      opened.forEach(id=>{const el=document.getElementById(id);if(el)el.open=true;});
      window.scrollTo(0,scroll);last=Date.parse(data.generated_at);failed=false;state();
    }catch(error){failed=true;status.setAttribute('data-stale','');status.textContent='Update failed — showing last snapshot. Refresh to retry.';}
    finally{busy=false;}
  }
  document.getElementById('mr-refresh').addEventListener('click',()=>{if(dirty){form.requestSubmit();return;}refresh();});
  auto.addEventListener('change',state);
  setInterval(()=>{if(auto.checked)refresh();else state();},60000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&auto.checked)refresh();});
  setInterval(state,15000);
  state();
})();
