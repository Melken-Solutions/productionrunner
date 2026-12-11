"use strict";
for(const form of document.querySelectorAll('[data-group-movement]')){
 const boxes=[...form.querySelectorAll('input[name=job]:not(:disabled)')],all=form.querySelector('[data-group-all]'),button=form.querySelector('[data-group-submit]');
 const update=()=>{const n=boxes.filter(b=>b.checked).length;button.disabled=n===0;all.checked=n>0&&n===boxes.length;all.indeterminate=n>0&&n<boxes.length;form.querySelector('[data-group-count]').textContent=n+' jobs selected';};
 boxes.forEach(b=>b.addEventListener('change',update));all.addEventListener('change',()=>{boxes.forEach(b=>b.checked=all.checked);update();});form.querySelector('[data-group-select-all]').hidden=false;update();
}
