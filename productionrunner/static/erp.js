document.querySelectorAll('[data-erp-request]').forEach(root=>{
 if(root.dataset.ready)return;root.dataset.ready='yes';
 const select=root.querySelector('[name=erp_path]'),source=select.closest('form').elements.source;
 if(!source)return;
 const defaults=JSON.parse(root.querySelector('[data-source-defaults]').textContent),required=root.querySelector('[data-required-references]'),optional=root.querySelector('[data-optional-references]');
 function show(reset){
  for(const option of select.options)if(option.value)option.hidden=option.dataset.source!==source.value;
  if(reset||!select.value)select.value=defaults[source.value]||'';
  const selected=select.selectedOptions[0],hint=[...root.querySelectorAll('[data-erp-hint]')].find(el=>el.dataset.erpHint===select.value);
  root.querySelector('[data-source-rule-summary]').textContent=hint?`${source.value.toUpperCase()} → ${hint.dataset.name}. Workflow applied automatically.`:'No default workflow for this source. Choose a workflow if needed.';
  const matching=[...select.options].filter(o=>o.value&&!o.hidden);
  root.querySelector('[data-workflow-choices]').open=!select.value&&matching.length>1;
  for(const label of [...root.querySelectorAll('[data-erp-field]')]){
   const item=hint?.querySelector(`[data-field="${label.dataset.erpField}"]`);
   if(item)label.firstChild.textContent=item.dataset.label+(item.dataset.required==='optional'?'':` — before ${item.dataset.required}`);
   (item&&item.dataset.required!=='optional'?required:optional).append(label);
  }
  optional.hidden=!optional.querySelector('[data-erp-field]');
  root.querySelectorAll('[data-erp-hint]').forEach(el=>el.hidden=el!==hint);
  root.querySelector('[data-workflow-summary]').hidden=!hint;
 }
 select.addEventListener('change',()=>show(false));source.addEventListener('change',()=>show(true));show(false);
});
document.querySelectorAll('[data-erp-preset]').forEach(button=>{button.addEventListener('click',()=>{const form=button.closest('form'),urgent=button.dataset.erpPreset==='urgent';form.elements.name.value=urgent?'Supporting-sheet urgent demand':'Standard ERP production order';form.elements.source.value=urgent?'smartsheet':'erp';form.elements.production_order_required.value='release';form.elements.sales_order_required.value=urgent?'approval':'optional';form.elements.sales_line_required.value=urgent?'approval':'optional';form.elements.support_reference_required.value=urgent?'approval':'optional';form.elements.checks.value=urgent?'Supporting item matches the ERP sales order and line, PN, revision and quantity.\nThe ERP item is released and clear to build.\nThe applicable production order is recorded.':'Production order matches the PN, revision and quantity.\nThe ERP production order is released and clear to build.';form.dispatchEvent(new Event('change',{bubbles:true}));});});
