document.querySelectorAll('[data-stock-finish]').forEach(select=>{
 const update=()=>{select.form.querySelector('[name=variant_version]').value=select.selectedOptions[0]?.dataset.version||'';};
 select.addEventListener('change',update);update();
});
