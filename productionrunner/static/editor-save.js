// Keep unsaved template edits in the page when validation or sign-in needs attention.
(() => {
 const form=document.querySelector('form[data-preserve-editor]');if(!form)return;
 const feedback=document.createElement('p');feedback.className='alert';feedback.setAttribute('role','alert');feedback.hidden=true;form.prepend(feedback);
 let saving=false;
 function show(message){feedback.textContent=message;feedback.hidden=false;feedback.scrollIntoView({block:'center',behavior:'smooth'});}
 form.addEventListener('submit',async event=>{
  event.preventDefault();if(saving)return;saving=true;
  const buttons=[...form.querySelectorAll('button')],disabled=buttons.map(button=>button.disabled);
  const submitter=event.submitter;
  try{
   show('Checking sign-in and saving your template…');buttons.forEach(button=>button.disabled=true);
   // Re-read only the CSRF token, never the version or edited values. Another tab
   // may have renewed sign-in. A different user/organization must not save this form.
   const check=await fetch(location.href,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(20000)});
   const current=new DOMParser().parseFromString(await check.text(),'text/html').querySelector('form[data-preserve-editor]');
   if(!check.ok||check.redirected||!current||current.dataset.editorIdentity!==form.dataset.editorIdentity){show('Not saved. Sign-in changed or expired. Sign in to the same account in another tab, then try again. Your entries are still here.');return;}
   const token=current.querySelector('[name=csrf]')?.value;
   if(!token){show('Not saved. Unable to verify sign-in. Your entries are still here; try again.');return;}
   const data=new FormData(form);data.set('csrf',token);
   if(submitter?.name)data.set(submitter.name,submitter.value);
   const response=await fetch(form.getAttribute('action')||location.href,{method:'POST',body:data,credentials:'same-origin',signal:AbortSignal.timeout(20000)});
   if(response.ok&&response.redirected){
    const destination=new URL(response.url);if(destination.pathname.includes('login')){show('Not saved. Sign in to the same account in another tab, then try again. Your entries are still here.');return;}
    document.dispatchEvent(new Event('productionrunner:saved'));location.assign(response.url);return;
   }
   const error=new DOMParser().parseFromString(await response.text(),'text/html').querySelector('[role=alert]')?.textContent?.trim();
   show('Not saved. '+(error||'The server could not confirm the save. Check the saved template before retrying.')+' Your entries are still on this page.');
  }catch{show('Save could not be confirmed. Your entries are still here. Check the saved template in another tab before retrying.');}
  finally{saving=false;buttons.forEach((button,index)=>button.disabled=disabled[index]);}
 });
})();
