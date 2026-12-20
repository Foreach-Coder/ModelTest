import {requestJSON, connectionModels, inspectConnection} from '/common/portal/static/js/common.js';
const root = document.querySelector('#connections-page');
if (root) {
  const $ = selector => root.querySelector(selector);
  const form = $('#connection-form'), dialog = $('#editor'), feedback = $('#feedback');
  const field = name => form.elements.namedItem(name);
  let records = [], editing = null, deleting = null, dirty = false;
  const showError = error => { $('#page-error').textContent = error.message; $('#page-error').hidden = false; };
  function showFeedback(message, error = false) { feedback.textContent = message; feedback.hidden = false; feedback.classList.toggle('error', error); }
  async function reload() {
    try { records = (await requestJSON('/common/connections/api')).connections; $('#page-error').hidden = true; render(); }
    catch (error) { showError(error); }
  }
  function button(label, action) { const node = document.createElement('button'); node.className = 'button text'; node.textContent = label; node.onclick = action; return node; }
  function render() {
    const query = $('#search').value.toLowerCase();
    const visible = records.filter(item => `${item.name} ${item.config.base_url || ''} ${item.defaults.model || ''}`.toLowerCase().includes(query));
    $('#rows').replaceChildren(); $('#count').textContent = `(${records.length})`; $('#empty').hidden = !!visible.length;
    for (const item of visible) {
      const row = document.createElement('tr');
      const name = document.createElement('td'), strong = document.createElement('strong'), address = document.createElement('span');
      strong.textContent = item.name; address.className = 'address'; address.textContent = item.config.base_url; address.title = address.textContent; name.append(strong, address); row.append(name);
      for (const text of ['API', item.defaults.model || '未设置']) { const cell = document.createElement('td'); cell.textContent = text; row.append(cell); }
      const status = document.createElement('td'), toggle = button(item.enabled ? '已启用' : '已停用', async () => { try { await requestJSON(`/common/connections/api/${item.id}`, {method:'PUT', body:JSON.stringify({enabled:!item.enabled})}); await reload(); } catch(error) { showError(error); } });
      toggle.className = `status button ${item.enabled ? 'on' : ''}`; toggle.setAttribute('aria-label', `${item.enabled ? '停用' : '启用'} ${item.name}`); status.append(toggle); row.append(status);
      const actions = document.createElement('td'); actions.append(button('编辑', () => open(item)), button('删除', () => { deleting=item; $('#delete-name').textContent=`删除“${item.name}”？`; $('#confirm-delete').showModal(); })); row.append(actions); $('#rows').append(row);
    }
  }
  function types() {
    field('base_url').required = true;
    $('#effort-field').hidden = ['messages','gemini'].includes(field('protocol').value);
    $('#inspect').disabled = !editing || dirty; $('#refresh-models').disabled = !editing || dirty;
  }
  function open(item = null) {
    editing = item; dirty = false; form.reset(); feedback.hidden = true; $('#models').replaceChildren();
    $('#editor-title').textContent = item ? '编辑连接' : '新建连接';
    if (item) {
      for (const key of ['name']) field(key).value = item[key];
      for (const key of ['base_url','protocol']) if (item.config[key] !== undefined) field(key).value = item.config[key];
      for (const key of ['model','reasoning_effort']) field(key).value = item.defaults[key] || '';
      field('enabled').checked = item.enabled;
    }
    $('#key-state').textContent = item?.has_key ? '（已保存）' : '';
    $('#clear-key-row').hidden = !item?.has_key;
    types(); dialog.showModal(); field('name').focus();
  }
  function markDirty() {
    dirty = true;
    $('#inspect').disabled = true;
    $('#refresh-models').disabled = true;
    if (editing) showFeedback('请先保存更改');
  }
  form.addEventListener('input', markDirty);
  form.addEventListener('change', markDirty);
  $('#add').onclick = () => open();
  $('#close').onclick = $('#cancel').onclick = () => dialog.close();
  dialog.addEventListener('close', () => { field('api_key').value = ''; feedback.textContent = ''; });
  field('protocol').onchange = types;
  $('#search').oninput = render;
  form.onsubmit = async event => {
    event.preventDefault(); const submit = form.querySelector('[type=submit]'); submit.disabled = true;
    const type='api';
    const payload={name:field('name').value.trim(),type,enabled:field('enabled').checked,config:{},defaults:{}};
    if (type === 'api') {
      payload.config={base_url:field('base_url').value.trim(),protocol:field('protocol').value};
      if (field('api_key').value) payload.config.api_key=field('api_key').value;
      if (editing && field('clear_api_key').checked) payload.clear_api_key=true;
    }
    payload.defaults={model:field('model').value.trim(),reasoning_effort:$('#effort-field').hidden ? '' : field('reasoning_effort').value};
    try { await requestJSON(`/common/connections/api${editing ? '/'+editing.id : ''}`, {method:editing ? 'PUT' : 'POST',body:JSON.stringify(payload)}); dialog.close(); await reload(); }
    catch(error) { showFeedback(error.message, true); } finally { submit.disabled=false; }
  };
  $('#inspect').onclick = async () => {
    $('#inspect').disabled=true;
    try {
      const status = await inspectConnection(editing.id);
      if (dirty) { showFeedback('请先保存更改'); return; }
      const lines=[status.available ? '连接可用' : '连接不可用'];
      if (status.version) lines.push(`版本：${status.version}`);
      if (status.authenticated === true) lines.push('登录已验证');
      if (status.credentials_present !== undefined) lines.push(status.credentials_present ? '发现已保存凭据' : '未发现已保存凭据');
      if (status.model) lines.push(`当前模型：${typeof status.model === 'object' ? status.model.model || '' : status.model}`);
      if (status.error) lines.push(status.error);
      showFeedback(lines.join('\n'), !!status.error);
    } catch(error) { showFeedback(error.message,true); } finally { $('#inspect').disabled=dirty || !editing; }
  };
  $('#refresh-models').onclick = async () => {
    $('#refresh-models').disabled=true;
    try { const {models}=await connectionModels(editing.id); if (dirty) { showFeedback('请先保存更改'); return; } $('#models').replaceChildren(...models.map(model => new Option(model.label,model.id))); showFeedback(`已获取 ${models.length} 个模型`); }
    catch(error) { showFeedback(error.message,true); } finally { $('#refresh-models').disabled=dirty || !editing; }
  };
  $('#delete-cancel').onclick = () => $('#confirm-delete').close();
  $('#delete-confirm').onclick = async () => { try { await requestJSON(`/common/connections/api/${deleting.id}`,{method:'DELETE'}); $('#confirm-delete').close(); await reload(); } catch(error) { $('#confirm-delete').close(); showError(error); } };
  reload();
}
