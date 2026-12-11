"use strict";
const search=document.getElementById('pack-group-search');
if(search)search.addEventListener('input',()=>{const value=search.value.trim().toLowerCase();document.querySelectorAll('#pack-group-jobs tbody tr').forEach(row=>{row.hidden=!row.querySelector('[name=job]').checked&&!row.textContent.toLowerCase().includes(value);});});
