(()=>{
const select=document.getElementById('delivery-destination'),kind=document.getElementById('delivery-kind'),input=document.querySelector('[name=destination]'),source=document.querySelector('[name=source]');
if(!select||!kind||!input||!source)return;
function update(){
 const warehouse=kind.value==='warehouse';
 for(const option of select.options)if(option.value){option.hidden=option.dataset.kind!==kind.value;option.disabled=option.hidden;}
 if(select.selectedOptions[0]?.disabled)select.value='';
 select.options[0].textContent=warehouse?'Choose warehouse':'New customer / other recipient';
 document.getElementById('delivery-destination-label').textContent=warehouse?'Which warehouse?':'Customer / delivery destination';
 select.required=warehouse;input.required=!warehouse&&!select.value;input.readOnly=!!select.value;
 if(select.value)input.value=select.selectedOptions[0].dataset.name;
 document.getElementById('delivery-recipient-label').hidden=warehouse||!!select.value;
 const available=[...select.options].some(o=>o.value&&!o.disabled);
 document.getElementById('delivery-choice-help').textContent=warehouse&&!available?'No warehouses configured yet. Ask Admin to classify destinations under Shipping setup.':warehouse?'Local Stock stays here; other warehouses require shipping.':'Choose a saved customer destination or enter a new recipient.';
}
source.addEventListener('change',()=>{kind.value=source.value==='erp'?'warehouse':'customer';select.value='';input.value='';update();});
kind.addEventListener('change',()=>{select.value='';input.value='';update();});select.addEventListener('change',()=>{if(!select.value)input.value='';update();});update();
})();
