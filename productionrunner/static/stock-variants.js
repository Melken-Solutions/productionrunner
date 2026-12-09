(() => {
  const container=document.getElementById('stock-lines');
  const rows=JSON.parse(document.getElementById('stock-variants').textContent);
  const destination=document.getElementById('stock-destination');
  function setup(line) {
    const choice=line.querySelector('[name=part_id]'),select=line.querySelector('[name=variant_id]'),version=line.querySelector('[name=variant_version]');
    function update() {
      const matches=rows.filter(v=>v.part_id===choice.value);
      select.replaceChildren(new Option(matches.length?'Choose finish / variant':'No variant required',''));
      matches.filter(v=>v.active).forEach(v=>{const option=new Option(v.label+(v.erp_pn?' · '+v.erp_pn:''),v.id);option.dataset.version=v.version;select.add(option);});
      select.required=matches.length>0;version.value='';
    }
    choice.addEventListener('change',update);
    select.addEventListener('change',()=>{version.value=select.selectedOptions[0]?.dataset.version||'';});
    line.querySelector('[data-remove-line]').addEventListener('click',()=>{line.remove();sync();});
    update();
  }
  function sync() {
    const lines=[...container.children],multiple=lines.length>1;
    lines.forEach((line,i)=>{line.querySelector('legend').textContent='Part '+(i+1);line.querySelector('[data-remove-line]').hidden=!multiple;});
    destination.required=multiple;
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
