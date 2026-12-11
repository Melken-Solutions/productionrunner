"use strict";
const form=document.getElementById('bulk-hot');
if(form){
 const boxes=Array.from(document.querySelectorAll('input[name="job"][form="bulk-hot"]')),all=document.getElementById('bulk-hot-all'),count=document.getElementById('bulk-hot-count'),button=form.querySelector('button');
 function update(){const n=boxes.filter(b=>b.checked).length;count.textContent=n+' selected';button.disabled=n===0||n>100;all.checked=n>0&&n===boxes.length;all.indeterminate=n>0&&n<boxes.length;}
 boxes.forEach(b=>b.addEventListener('change',update));all.addEventListener('change',()=>{boxes.forEach(b=>b.checked=all.checked);update();});form.querySelector('[data-bulk-all]').hidden=false;update();
}
