(()=>{const form=document.querySelector('[data-packing-form]');if(!form)return;
const qty=form.querySelector('[name=quantity]');
for(const button of form.querySelectorAll('[data-quantity-change]'))button.addEventListener('click',()=>{qty.value=Math.max(1,Math.min(Number(qty.max),(Number(qty.value)||1)+Number(button.dataset.quantityChange)));qty.dispatchEvent(new Event('change',{bubbles:true}));});
form.querySelector('[data-all-quantity]')?.addEventListener('click',()=>{qty.value=qty.max;qty.dispatchEvent(new Event('change',{bubbles:true}));});
form.querySelector('[data-select-all]')?.addEventListener('click',()=>{const units=[...form.querySelectorAll('[name=unit_id]')];const select=!units.every(x=>x.checked);units.forEach(x=>x.checked=select);form.dispatchEvent(new Event('change',{bubbles:true}));});
function update(){const radios=[...form.querySelectorAll('input[type=radio]')];const names=new Set(radios.map(r=>r.name));const selected=radios.filter(r=>r.checked);const failed=selected.some(r=>r.value==='fail');form.querySelector('[data-packing-problem]').hidden=!failed;form.querySelector('[data-pack-submit]').disabled=failed||selected.length!==names.size||(!qty&&!form.querySelector('[name=unit_id]:checked'));}
form.addEventListener('change',update);update();})();
