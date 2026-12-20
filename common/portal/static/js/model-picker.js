// A shared presentation control; model loading stays with each module.
for (const picker of document.querySelectorAll('.model-picker')) {
  const input = picker.querySelector('input');
  const catalog = picker.querySelector('select');
  const refresh = picker.querySelector('.model-picker-refresh');
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'model-picker-toggle';
  toggle.setAttribute('aria-label', '选择模型');
  toggle.setAttribute('aria-haspopup', 'listbox');
  toggle.innerHTML = '<span class="model-picker-arrow" aria-hidden="true"></span>';
  picker.querySelector('.model-picker-arrow').remove();
  picker.insertBefore(toggle, refresh);
  catalog.tabIndex = -1;
  catalog.setAttribute('aria-hidden', 'true');
  const menu = document.createElement('div');
  menu.className = 'model-picker-menu';
  menu.id = `${input.id}-menu`;
  menu.setAttribute('role', 'listbox');
  menu.setAttribute('aria-label', '模型');
  picker.append(menu);
  toggle.setAttribute('aria-controls', menu.id);

  function close() {
    menu.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
  }
  function open() {
    if (input.matches(':disabled')) return;
    const choices = [...catalog.options].filter(option => option.value && !option.disabled);
    menu.replaceChildren();
    for (const choice of choices) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'model-picker-option';
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', String(input.value === choice.value));
      const name = document.createElement('span');
      name.textContent = choice.value;
      row.append(name);
      if (choice.label !== choice.value) {
        const label = document.createElement('span');
        label.className = 'model-picker-name';
        label.textContent = choice.label;
        row.append(label);
      }
      row.addEventListener('click', () => {
        catalog.value = choice.value;
        input.value = choice.value;
        catalog.dispatchEvent(new Event('change', {bubbles: true}));
        close();
        input.focus();
      });
      menu.append(row);
    }
    if (!choices.length) {
      const empty = document.createElement('p');
      empty.className = 'model-picker-empty';
      empty.textContent = '暂无可选模型';
      menu.append(empty);
    }
    menu.hidden = false;
    toggle.setAttribute('aria-expanded', 'true');
  }
  toggle.addEventListener('click', () => menu.hidden ? open() : close());
  picker.addEventListener('keydown', event => {
    if (event.key === 'Escape') { close(); input.focus(); return; }
    if (event.key === 'Tab') { close(); return; }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    if (['Home', 'End'].includes(event.key) && menu.hidden) return;
    event.preventDefault();
    if (menu.hidden) open();
    const rows = [...menu.querySelectorAll('[role=option]')];
    if (!rows.length) return;
    const current = rows.indexOf(document.activeElement);
    const index = event.key === 'Home' ? 0 : event.key === 'End' ? rows.length - 1
      : current < 0 ? (event.key === 'ArrowDown' ? 0 : rows.length - 1)
      : (current + (event.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length;
    rows[index].focus();
  });
  document.addEventListener('pointerdown', event => { if (!picker.contains(event.target)) close(); });
  picker.addEventListener('focusout', event => { if (!picker.contains(event.relatedTarget)) close(); });
  refresh.addEventListener('click', close);
  new MutationObserver(close).observe(catalog, {childList: true, attributes: true, attributeFilter: ['disabled', 'hidden']});
  close();
}
