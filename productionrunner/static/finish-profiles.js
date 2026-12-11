(() => {
 const form=document.getElementById('finish-profile-apply');if(!form)return;
 const rows=Array.from(form.querySelectorAll('[data-finish-part]')),search=document.getElementById('finish-part-search');
 function update(){let count=0;rows.forEach(row=>{const checked=row.querySelector('[name=part_id]').checked;count+=Number(checked);row.querySelectorAll('[data-part-field]').forEach(el=>{el.disabled=!checked;el.required=checked&&el.hasAttribute('data-required');});});form.querySelector('[data-selected-count]').textContent=count+' parts selected'+(count>100?' — choose at most 100':'');document.getElementById('finish-apply-submit').disabled=count===0||count>100;}
 search.addEventListener('input',()=>{const value=search.value.trim().toLowerCase();rows.forEach(row=>{row.hidden=!row.dataset.search.toLowerCase().includes(value);if(row.hidden)row.querySelector('[name=part_id]').checked=false;});update();});
 form.addEventListener('change',update);
 document.getElementById('finish-select-visible').addEventListener('click',()=>{let count=0;rows.forEach(row=>{const check=row.querySelector('[name=part_id]');check.checked=!row.hidden&&!check.disabled&&count++<100;});update();});
 document.getElementById('finish-clear').addEventListener('click',()=>{rows.forEach(row=>row.querySelector('[name=part_id]').checked=false);update();});update();
})();
