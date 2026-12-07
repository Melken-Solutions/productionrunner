(()=>{
const form=document.querySelector('.inspection-form');if(!form)return;
const accept=form.querySelector('[data-accept]'),hold=form.querySelector('[data-hold]'),reason=form.querySelector('[name=failure_reason]');
function update(){
 const groups=[...form.querySelectorAll('.inspection-check')];
 const failed=!!form.querySelector('input[type=radio][value=fail]:checked');
 const complete=groups.every(g=>g.querySelector('input:checked'));
 accept.disabled=failed||!complete;
 const progress=form.querySelector('[data-check-progress]');if(progress)progress.textContent=`${groups.filter(g=>g.querySelector('input:checked')).length} of ${groups.length} checks recorded${failed?' · A failed check must be held.':''}`;
 form.querySelector('.inspection-hold').hidden=!failed;
 reason.required=failed;
 form.querySelector('[data-inspection-hint]').textContent=failed?'Choose a reason, then hold for correction.':complete?'Confirm quantity and accept.':'Choose Pass or Fail for each check.';
}
const passAll=form.querySelector('[data-pass-all]');
if(passAll){passAll.hidden=false;passAll.addEventListener('click',()=>{for(const group of form.querySelectorAll('.inspection-check')){if(!group.querySelector('input:checked'))group.querySelector('input[value=pass]').checked=true;}update();});}
form.addEventListener('change',update);
hold.addEventListener('click',()=>{form.querySelector('.inspection-hold').hidden=false;reason.required=true;for(const e of form.querySelectorAll('[name=measurement_value]')){e.required=false;if(!e.value)e.closest('.measurement-row').querySelectorAll('input,select').forEach(x=>x.disabled=true);}});
accept.addEventListener('click',()=>{reason.required=false;for(const row of form.querySelectorAll('.measurement-row')){row.querySelectorAll('input,select').forEach(x=>x.disabled=false);row.querySelector('input').required=true;}});
form.querySelector('[data-add-measurement]')?.addEventListener('click',()=>{const list=form.querySelector('[data-measurements]');if(list.children.length>=30)return;const row=list.firstElementChild.cloneNode(true);row.querySelector('input').value='';row.querySelectorAll('input,select').forEach(x=>x.disabled=false);const remove=document.createElement('button');remove.type='button';remove.className='secondary';remove.textContent='Remove measurement';remove.addEventListener('click',()=>row.remove());row.append(remove);list.append(row);row.querySelector('input').focus();});
update();
})();
