(() => {
 const form=document.getElementById('release-flow');if(!form)return;
 const status=document.getElementById('release-progress'),button=form.querySelector('button');let running=false;
 form.addEventListener('submit',async event=>{
  event.preventDefault();if(running||!form.reportValidity())return;
  running=true;const body=new URLSearchParams(new FormData(form));button.disabled=true;
  status.textContent='Checking and releasing… Please wait for confirmation.';
  try{
   const response=await fetch(form.action,{method:'POST',body,credentials:'same-origin'});
   const destination=new URL(response.url);
   if(response.ok&&response.redirected&&destination.origin===location.origin&&destination.pathname.startsWith('/tickets/')){document.dispatchEvent(new Event('productionrunner:saved'));location.assign(destination.href);return;}
   if(response.redirected&&destination.pathname==='/login')throw Error('Sign-in expired. Sign in and open the saved request to check its status.');
   const doc=new DOMParser().parseFromString(await response.text(),'text/html');
   throw Error(doc.querySelector('main')?.textContent.trim()||'Release was not confirmed. Open the saved request to check its status.');
  }catch(error){
   status.textContent=error.message+' If the connection failed, retry this same review or open the saved request. Do not assume release succeeded until confirmed.';
   status.classList.add('alert');button.disabled=false;running=false;
  }
 });
})();
