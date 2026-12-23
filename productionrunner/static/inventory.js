(() => {
  const rows = [...document.querySelectorAll('[data-inventory-row]')];
  const search = document.getElementById('inventory-search');
  search.addEventListener('input', () => {
    const query = search.value.trim().toLowerCase();
    for (const row of rows) {
      row.hidden = ![row.cells[0], row.cells[1]].some(cell => cell.textContent.toLowerCase().includes(query));
    }
    document.getElementById('stock-empty').hidden = rows.some(row => !row.hidden);
  });

  const form = document.getElementById('inventory-adjust');
  if (!form) return;
  const dialog = document.getElementById('stock-dialog');
  const choices = JSON.parse(document.getElementById('inventory-choices').textContent);
  const {part_id:part, variant_id:finish, variant_version:version, entry_mode:mode, quantity, reason} = form.elements;
  const parts = [...part.options];
  const balances = new Map(rows.map(row => [JSON.stringify(JSON.parse(row.dataset.key)), row.dataset.count]));

  function refresh() {
    const counting = mode.value === 'count';
    const selected = finish.selectedOptions[0];
    version.value = selected?.dataset.version || '';
    reason.closest('label').hidden = counting;
    document.getElementById('qty-label').textContent = counting ? 'Total on hand' : 'Change in pieces';
    quantity.placeholder = counting ? 'Total usable pieces' : '10 to add or -4 to remove';
    if (counting) quantity.min = '0';
    else quantity.removeAttribute('min');
    const {pn, rev} = part.selectedOptions[0].dataset;
    const count = balances.get(JSON.stringify([pn, rev, selected?.dataset.key || '']));
    const current = count !== undefined && finish.validity.valid ? 'On hand now: ' + count + '. ' : '';
    document.getElementById('stock-guide').textContent = current + (counting
      ? 'Include reserved and packed pieces in your count.' : 'Enter only the amount to add or remove.') + ' This does not update your ERP.';
  }

  function selectPart(optionId) {
    const data = choices[part.value] || {options:[],required:false};
    finish.replaceChildren(new Option(data.required ? 'Choose finish' : 'Unspecified / no finish',''));
    for (const v of data.options) {
      const option = new Option(v.label,v.id);
      option.dataset.version = v.version;
      option.dataset.key = v.profile_id || v.id;
      finish.add(option);
    }
    finish.required = data.required;
    finish.value = optionId ?? data.default_id ?? '';
    refresh();
  }

  function open(partId = '', optionId) {
    form.reset();
    part.value = partId;
    selectPart(optionId);
    dialog.showModal();
    (partId ? quantity : part).focus();
  }
  document.getElementById('open-adjust').onclick = () => open();
  document.getElementById('cancel-adjust').onclick = () => dialog.close();
  part.onchange = () => selectPart();
  finish.onchange = refresh;
  mode.onchange = () => { quantity.value = ''; refresh(); };

  for (const row of rows) {
    const [pn,rev,key] = JSON.parse(row.dataset.key);
    const id = parts.find(p => p.dataset.pn === pn && p.dataset.rev === rev)?.value;
    const data = choices[id];
    const matches = data?.options.filter(v => (v.profile_id || v.id) === key) || [];
    const button = row.querySelector('[data-adjust]');
    if (!data || (key ? matches.length !== 1 : data.required)) {
      button.replaceWith('Review catalog');
      continue;
    }
    button.onclick = () => open(id, matches[0]?.id || '');
  }
})();
