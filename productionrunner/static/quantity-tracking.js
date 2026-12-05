(() => {
 document.querySelectorAll('[data-quantity-tracking]').forEach(root=>{
  const mode=root.querySelector('[name=tracking]'),lot=root.querySelector('[name=lot_size]'),label=root.querySelector('[data-lot-quantity]'),summary=root.querySelector('[data-traveler-summary]'),total=Number(root.dataset.total);
  function update(){
   const lots=mode.value==='lot';label.hidden=!lots;lot.disabled=!lots;lot.required=lots;
   if(!lots){summary.textContent=mode.value==='batch'?`One traveler will carry all ${total} pieces. No automatic split.`:`${total} individual serial travelers. Enter one unique serial number per piece.`;return;}
   const size=Number(lot.value);
   if(!Number.isInteger(size)||size<1||size>total){summary.textContent='Choose a lot quantity to see how many travelers will be created.';return;}
   const count=Math.ceil(total/size),remainder=total%size;
   summary.textContent=`${count} production traveler${count===1?'':'s'} · ${size} pieces per lot${remainder?`, final lot ${remainder} pieces`:''} · ${total} pieces total.`;
  }
  mode.addEventListener('change',update);lot.addEventListener('input',update);update();
 });
})();
