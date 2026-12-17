(() => {
  const container=document.getElementById('stock-lines');
  const rows=JSON.parse(document.getElementById('stock-variants').textContent);
  const destination=document.getElementById('stock-destination');
  function setup(line) {
    const choice=line.querySelector('[name=part_id]'),select=line.querySelector('[name=variant_id]'),version=line.querySelector('[name=variant_version]');
    function update() {
      const data=rows[choice.value]||{options:[],required:false};
      select.replaceChildren(new Option(!choice.value?'Choose a part first':data.required?'Choose finish / variant':'No finish specified / as stocked',''));
      data.options.forEach(v=>{const option=new Option(v.choice_label+(data.inventory?' · '+v.available+' available':''),v.id);option.dataset.version=v.version;select.add(option);});
      select.required=data.required;
      select.value=data.default_id||'';
      version.value=select.selectedOptions[0]?.dataset.version||'';
    }
    function availability(){const data=rows[choice.value];let note=line.querySelector('[data-inventory-available]');if(!data?.inventory){if(note)note.remove();return;}if(!note){note=document.createElement('p');note.dataset.inventoryAvailable='';line.append(note);}const amount=select.value?data.options.find(v=>v.id===select.value)?.available:data.available;note.textContent=`${amount??0} pieces available in Main stock. Availability is checked again when saving.`;}
    choice.addEventListener('change',()=>{update();availability();});select.addEventListener('change',availability);
    select.addEventListener('change',()=>{version.value=select.selectedOptions[0]?.dataset.version||'';});
    line.querySelector('[data-remove-line]').addEventListener('click',()=>{line.remove();sync();});
    update();availability();
  }
  function sync() {
    const lines=[...container.children],multiple=lines.length>1;
    lines.forEach((line,i)=>{line.querySelector('legend').textContent='Part '+(i+1);line.querySelector('[data-remove-line]').hidden=!multiple;});
    destination.required=multiple;
    const newAddress=document.getElementById('stock-new-destination');
    newAddress.hidden=destination.value!=='new';
    newAddress.querySelectorAll('input,textarea').forEach(el=>{el.required=!newAddress.hidden;el.disabled=newAddress.hidden;});
    const recipient=document.getElementById('stock-recipient');
    recipient.hidden=multiple||!!destination.value;
    recipient.querySelector('input').required=!recipient.hidden;
    document.getElementById('stock-group-note').hidden=!multiple;
    document.getElementById('stock-create').textContent=multiple?'Create pick list':'Create stock traveler';
    document.getElementById('stock-add-line').disabled=lines.length>=30;
  }
  document.getElementById('stock-add-line').addEventListener('click',()=>{
    if(container.children.length>=30)return;
    const line=container.firstElementChild.cloneNode(true);
    line.querySelectorAll('input,select').forEach(el=>{el.value='';});
    container.append(line);setup(line);sync();line.querySelector('[name=part_id]').focus();
  });
  setup(container.firstElementChild);destination.addEventListener('change',sync);sync();
})();
