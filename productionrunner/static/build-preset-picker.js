(() => {
 const button=document.getElementById('build-preset-apply');if(!button)return;
 const presets=JSON.parse(document.getElementById('build-presets-data').textContent);
 button.addEventListener('click',()=>{
  const preset=presets.find(p=>p.id===document.getElementById('build-preset-choice').value);
  if(!preset || preset.unavailable)return;
  const root=document.getElementById('request-job-plan');
  const old=JSON.parse(document.getElementById('request-plan-json').value||'{}');
  if(old.steps?.some(s=>s.name||s.instructions) && !confirm('Replace the internal route and final-stage checks with this preset? Existing outside processing and inspection requirements will be kept.'))return;
  const plan=structuredClone(preset.plan);
  (old.steps||[]).forEach((step,index)=>{if(step.outside)plan.steps.splice(Math.min(index,plan.steps.length),0,step);});
  if(plan.steps.length>20){document.getElementById('build-preset-status').textContent='This plan exceeds 20 operations including outside processing. Remove an operation first.';return;}
  for(const key of ['independent_required','measurements_required'])if(old.inspection?.[key])plan.inspection[key]=true;
  plan.dxf_required=plan.dxf_required||old.dxf_required;
  if(old.overlap!==undefined)plan.overlap=old.overlap;
  root.dispatchEvent(new CustomEvent('loadtemplate',{detail:plan}));
  const missing=[...plan.steps,plan.inspection,plan.packing,plan.shipping].filter(s=>!s.outside&&!s.station_id).length;
  document.getElementById('build-preset-status').textContent=preset.name+' applied. '+(missing?missing+' station choices remaining. ':'Stations filled. ')+'Review the plan below; it is not saved until approved.';
 });
})();
