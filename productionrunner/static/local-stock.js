(()=>{
const select=document.getElementById('delivery-destination'),kind=document.getElementById('delivery-kind'),input=document.querySelector('[name=destination]'),source=document.querySelector('[name=source]');
if(!select||!kind||!input||!source)return;
const defaults=JSON.parse(document.getElementById('delivery-source-defaults').textContent);
function update(){
 const undecided=!kind.value;
 const warehouse=kind.value==='warehouse';
 for(const option of select.options)if(option.value){option.hidden=option.dataset.kind!==kind.value;option.disabled=option.hidden;}
 if(select.selectedOptions[0]?.disabled)select.value='';
 select.options[0].textContent=warehouse?'Choose warehouse':'New customer / other recipient';
 document.getElementById('delivery-destination-label').textContent=warehouse?'Which warehouse?':'Customer / delivery destination';
 select.disabled=undecided;select.required=warehouse;input.required=!undecided&&!warehouse&&!select.value;input.readOnly=!!select.value;
 if(select.value)input.value=select.selectedOptions[0].dataset.name;
 const local=select.selectedOptions[0]?.dataset.local==='yes';
 const form=select.closest('form');form.dataset.localStock=local?'yes':'no';
 const schedule=form.querySelector('.delivery-schedule');if(schedule){schedule.hidden=local;const mode=form.elements.namedItem('delivery_mode');if(local&&mode?.value!=='together'){mode.value='together';mode.dispatchEvent(new Event('change',{bubbles:true}));}}
 form.querySelectorAll('[data-stage=packing],[data-stage=shipping]').forEach(row=>row.hidden=local);
 const note=form.querySelector('[data-final-stages-note]');if(note)note.textContent=local?'After production and required quality acceptance, finished pieces are received into local inventory automatically. No packing or shipping.':'After production: inspection → packing → shipping. Outside return inspection remains at its position in the production route.';
 form.dispatchEvent(new CustomEvent('planchange',{bubbles:true}));
 document.getElementById('delivery-recipient-label').hidden=undecided||warehouse||!!select.value;
 const available=[...select.options].some(o=>o.value&&!o.disabled);
 document.getElementById('delivery-choice-help').textContent=undecided?'Choose warehouse or customer delivery. Your organization has not set a default for this source.':warehouse&&!available?'No warehouses configured yet. Ask Admin to classify destinations under Shipping setup.':warehouse?'Local Stock stays here; other warehouses require shipping.':'Choose a saved customer destination or enter a new recipient.';
}
source.addEventListener('change',()=>{kind.value=defaults[source.value]||'';select.value='';input.value='';update();});
kind.addEventListener('change',()=>{select.value='';input.value='';update();});select.addEventListener('change',()=>{if(!select.value)input.value='';update();});update();
})();
