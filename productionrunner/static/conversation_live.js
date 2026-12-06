(() => {
 const root=document.querySelector('[data-conversation-live]');if(!root)return;
 const history=root.querySelector('[data-message-history]'),status=root.querySelector('[data-live-status]');
 let version=Number(root.dataset.version),busy=false;
 async function refresh(){
  if(document.hidden||busy)return;busy=true;
  try{
   const response=await fetch(root.dataset.feed,{cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(10000)});
   if(!response.ok||response.redirected)throw Error();
   const data=await response.json();if(!Number.isInteger(data.version)||!Number.isInteger(data.latest)||typeof data.html!=='string')throw Error();
   if(data.version!==version){
    const position=history.scrollTop,atEnd=history.scrollHeight-history.clientHeight-position<40;
    history.innerHTML=data.html;history.scrollTop=atEnd?history.scrollHeight:position;
    document.querySelectorAll('input[name="version"]').forEach(input=>{input.value=data.version;});
    document.querySelector('[data-thread-status]').textContent=data.status;
    document.querySelector('[data-thread-owner]').textContent=data.owner;
    version=data.version;
   }
   status.textContent='Live · Replies update automatically';
   // Mark only visible, rendered conversation content as read. Hidden tabs do not poll.
   const bounds=history.getBoundingClientRect();
   if(!document.hidden&&bounds.bottom>0&&bounds.top<innerHeight&&data.latest&&history.scrollHeight-history.clientHeight-history.scrollTop<40){
    const read=await fetch(root.dataset.read,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({csrf:root.dataset.csrf,last:data.latest}),signal:AbortSignal.timeout(10000)});
    if(!read.ok||read.redirected)throw Error();
   }
  }catch{status.textContent='Reconnecting · Replies may be out of date';}finally{busy=false;}
 }
 history.scrollTop=history.scrollHeight;
 refresh();setInterval(refresh,5000);window.addEventListener('online',refresh);document.addEventListener('visibilitychange',refresh);
})();
