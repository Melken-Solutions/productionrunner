(() => {
  const all=document.getElementById('stock-pick-all');if(!all)return;
  const picks=[...document.querySelectorAll('[name=job]')];
  all.addEventListener('change',()=>picks.forEach(p=>{p.checked=all.checked;}));
  picks.forEach(p=>p.addEventListener('change',()=>{all.checked=picks.every(x=>x.checked);all.indeterminate=picks.some(x=>x.checked)&&!all.checked;}));
})();
