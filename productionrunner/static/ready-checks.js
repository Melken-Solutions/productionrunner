(() => {
for(const button of document.querySelectorAll('[data-mark-ready]')){button.addEventListener('click',()=>{
 const form=button.closest('form');const checks=[...form.querySelectorAll('input[type=radio]')].filter(r=>/^(packing_check_|departure_check_|manifest_check_)/.test(r.name));
 const failed=new Set(checks.filter(r=>r.checked&&r.value==='fail').map(r=>r.name));
 for(const r of checks)if(r.value==='pass'&&!failed.has(r.name))r.checked=true;
 form.querySelector('[data-ready-feedback]').textContent=failed.size?'Other checks marked ready. Resolve each Problem separately before continuing.':'All checks marked ready. Confirm the quantity and physical action before submitting.';
 form.dispatchEvent(new Event('change',{bubbles:true}));
});button.hidden=false;}
for(const select of document.querySelectorAll('[name=verification_result]')){
 const details=select.closest('fieldset')?.querySelector('[data-verification-details]');if(!details)continue;
 const field=details.querySelector('textarea');const update=()=>{const required=Boolean(select.value)&&select.value!=='checks_passed';field.required=required;details.open=required;};select.addEventListener('change',update);update();
}
})();
