(() => {
 const form=document.getElementById('planner-form'),choice=document.getElementById('part-choice'),select=document.getElementById('variant-choice');if(!form||!choice||!select)return;
 const catalog=JSON.parse(document.getElementById('variant-catalog').textContent),saved=JSON.parse(document.getElementById('variant-selected').textContent);
 const box=document.getElementById('variant-fields'),description=document.getElementById('variant-description'),root=document.getElementById('request-job-plan');

 const defaultId=JSON.parse(document.getElementById('variant-default').textContent);
 function options(){const specific=catalog.filter(v=>v.part_id===choice.value);return specific.concat(catalog.filter(v=>v.part_id===null&&!specific.some(s=>s.profile_id===v.id||s.label.toLowerCase()===v.label.toLowerCase())));}
 function field(name,value){const el=form.elements.namedItem(name);if(!el)return;el.value=value||'';el.dispatchEvent(new Event('change',{bubbles:true}));}
 function populate(initial=false){
  select.disabled=false;
  if(form.elements.material_id)form.elements.material_id.disabled=false;
  const rows=choice.value?options():[],active=rows.filter(v=>v.active);
  select.replaceChildren(new Option(rows.length?'Choose finish / variant':'No finishes configured',''));
  active.forEach(v=>select.add(new Option(v.label+(v.erp_pn?' · '+v.erp_pn:''),v.id)));
  select.required=rows.some(v=>v.part_id===choice.value);box.hidden=false;select.disabled=!choice.value;
  if(initial&&saved&&saved.part_id===choice.value){if(!active.some(v=>v.id===saved.id))select.add(new Option(saved.label+' — unavailable; choose another',saved.id));select.value=saved.id;}
  else{field('variant_version','');description.textContent=rows.length?'Choose the finish for this job. Shared finishes use your selected material; part-specific options apply their approved material.':'';}
  if(!saved){const defaultFinish=catalog.find(v=>v.id===defaultId&&v.active);const matches=active.filter(v=>defaultFinish&&(v.id===defaultId||v.profile_id===defaultId||v.label.toLowerCase()===defaultFinish.label.toLowerCase()));if(matches.length===1){select.value=matches[0].id;apply();}}
  if(initial&&saved){description.textContent='Saved selection: '+saved.label+'. Use Apply selected variant to refresh its catalog settings.';if(form.elements.material_id)form.elements.material_id.disabled=saved.selection_kind!=='production_finish_profile';}
 }
 function apply(){
  const v=options().find(v=>v.active&&v.id===select.value);field('variant_version',v?.version||'');
  const material=form.elements.namedItem('material_id');if(material)material.disabled=Boolean(v&&v.material_id);
  if(!v)return;
  if(v.material_id)field('material_id',v.material_id);
  const plan=JSON.parse(document.getElementById('request-plan-json').value||'{}'),external=form.elements.namedItem('outside_required');
  {
   const outsideIndex=(plan.steps||[]).findIndex(s=>s.outside);
   plan.steps=(plan.steps||[]).filter(s=>!s.outside);
   if(v.outside)plan.steps.splice(outsideIndex<0?plan.steps.length:outsideIndex,0,{name:v.outside.service,station_id:0,outside:true,instructions:v.outside.instructions,criteria:v.outside.inspection_requirements,first_piece:false});
   root.dispatchEvent(new CustomEvent('loadtemplate',{detail:plan}));
   external.checked=Boolean(v.outside);
   ['vendor','service','instructions','inspection_requirements'].forEach(k=>field('outside_'+k,v.outside?.[k]));
   field('outside_due_date','');field('outside_reference','');external.dispatchEvent(new Event('change',{bubbles:true}));
  }

  description.textContent=v.label+(v.material_name?' · Material: '+v.material_name:' · Choose the material for this job')+(v.erp_pn?' · ERP item: '+v.erp_pn:'')+(v.outside?' · Finishing step applied: '+v.outside.service+'. Review the route and enter this order’s vendor return date and PO.':' · Review the shared production route.');
 }
 choice.addEventListener('change',()=>{populate();});
 select.addEventListener('change',apply);
 document.getElementById('apply-variant').addEventListener('click',apply);
 form.addEventListener('part-template-loaded',()=>{if(select.value)apply();});
 form.elements.namedItem('material_id')?.addEventListener('input',()=>{const v=catalog.find(v=>v.id===select.value);if(v&&v.material_id&&form.elements.material_id.value!==String(v.material_id))description.textContent='This variant uses '+v.material_name+'. Saving keeps its approved material; change the variant to use different stock.';});
 populate(true);
})();
