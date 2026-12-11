(() => {
 const list=document.getElementById('preset-steps');if(!list)return;
 const button=document.getElementById('preset-add');
 function update(){[...list.children].forEach((row,i)=>{row.querySelector('[data-number]').textContent=i+1;row.querySelector('[data-action=up]').disabled=i===0;row.querySelector('[data-action=down]').disabled=i===list.children.length-1;});button.disabled=list.children.length>=20;}
 function add(ref={}){const row=document.getElementById('preset-step').content.firstElementChild.cloneNode(true);
 const select=row.querySelector('[name=operation_key]');if(ref.key && ![...select.options].some(o=>o.value===ref.key))select.add(new Option('Unavailable operation — replace',ref.key));
 select.value=ref.key||'';row.querySelector('[name=station_id]').value=ref.station_id||'';
 row.addEventListener('click',e=>{const action=e.target.dataset.action;if(action==='remove')row.remove();if(action==='up'&&row.previousElementSibling)list.insertBefore(row,row.previousElementSibling);if(action==='down'&&row.nextElementSibling)list.insertBefore(row.nextElementSibling,row);update();});
 list.append(row);update();}
 button.addEventListener('click',()=>add());
 const initial=JSON.parse(document.getElementById('preset-initial').textContent);(initial.length?initial:[{}]).forEach(add);
})();
