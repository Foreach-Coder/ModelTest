// Standalone review prototype. No requests, persistent storage, or real secrets.
const $ = id => document.getElementById(id);
const names = {api: 'API', codex: 'Codex', dsh: 'DeepSeek Harness'};
const icons = {api: '↗', codex: '&gt;_', dsh: '≈'};
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let connections = [
  {id:'preview-api',name:'本地代理',type:'api',base:'http://127.0.0.1:8080/v1',protocol:'responses',model:'',effort:'',hasKey:false,enabled:true},
  {id:'preview-codex',name:'本机 Codex',type:'codex',path:'',model:'',effort:'',enabled:true},
  {id:'preview-dsh',name:'DeepSeek 桌面版',type:'dsh',path:'',enabled:false},
];
let filter = 'all', editing = null, deleting = null, toastTimer;
function toast(message) { $('toast').textContent = message; $('toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').hidden = true, 3200); }
function render() {
  const query = $('search').value.toLowerCase().trim();
  const shown = connections.filter(c => (filter === 'all' || c.type === filter) && `${c.name} ${c.base || c.path || ''} ${names[c.type]}`.toLowerCase().includes(query));
  $('total').textContent = connections.length;
  $('shown').textContent = `共 ${shown.length} 个连接`;
  $('empty').hidden = shown.length > 0;
  $('rows').innerHTML = shown.map(c => `<tr><td><div class="connection-cell"><span class="type-icon ${c.type}">${icons[c.type]}</span><div><strong>${escapeHtml(c.name)}</strong><span class="type-label">${names[c.type]}</span><small title="${escapeHtml(c.base || c.path || '自动检测')}">${escapeHtml(c.base || c.path || '自动检测')}</small></div></div></td><td><span class="model ${c.model ? '' : 'muted'}">${escapeHtml(c.type === 'dsh' ? '跟随桌面版' : c.model || '测试时选择')}</span></td><td><span class="status">${!c.enabled ? '已停用' : c.type === 'api' && !c.hasKey ? '待填写密钥' : '未检查'}</span></td><td><button type="button" class="switch" role="switch" aria-checked="${c.enabled}" aria-label="启用 ${escapeHtml(c.name)}" data-toggle="${c.id}"></button></td><td><div class="actions"><button class="row-action" data-edit="${c.id}">编辑</button><button class="row-action delete" data-delete="${c.id}">删除</button></div></td></tr>`).join('');
}
function fields() {
  const type = $('type').value;
  $('api-fields').hidden = type !== 'api'; $('local-fields').hidden = type === 'api'; $('model-fields').hidden = type === 'dsh';
  $('base-url').required = type === 'api';
  $('api-fields').querySelectorAll('input, select, button').forEach(e => e.disabled = type !== 'api');
  $('local-fields').querySelectorAll('input, button').forEach(e => e.disabled = type === 'api');
  $('model-fields').querySelectorAll('input, button').forEach(e => e.disabled = type === 'dsh');
  $('path-label').textContent = '程序路径（可选）';
  $('dsh-defaults').hidden = type !== 'dsh';
  $('clear-key-row').hidden = !editing?.hasKey || type !== 'api';
  $('key-state').textContent = editing?.hasKey ? '已保存' : '未设置';
  $('api-key').placeholder = editing?.hasKey ? '留空保留原密钥' : '输入 API Key';
  $('form-feedback').hidden = true;
}
function openEditor(id = null, type = 'api') {
  editing = connections.find(c => c.id === id) || null;
  $('connection-form').reset(); $('type').value = editing?.type || type; $('type').disabled = Boolean(editing);
  $('editor-title').textContent = editing ? '编辑连接' : '新建连接';
  $('name').value = editing?.name || ''; $('protocol').value = editing?.protocol || 'responses';
  $('base-url').value = editing?.base || ''; $('path').value = editing?.path || '';
  $('model').value = editing?.model || ''; $('effort').value = editing?.effort || '';
  $('enabled').checked = editing?.enabled ?? true;
  $('api-key').type = 'password'; $('toggle-key').textContent = '显示'; $('toggle-key').setAttribute('aria-label','显示输入的密钥');
  fields(); $('editor').showModal(); $('name').focus();
}
function previewAction() { $('form-feedback').textContent = '预览暂不支持此操作'; $('form-feedback').hidden = false; }
$('add').addEventListener('click',()=>openEditor());
document.querySelectorAll('[data-preview-nav]').forEach(b=>b.addEventListener('click',()=>toast('此页面暂未开放')));
document.querySelectorAll('[data-filter]').forEach(b=>b.addEventListener('click',()=>{filter=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(t=>{t.classList.toggle('active',t===b);t.setAttribute('aria-pressed',String(t===b));});render();}));
$('search').addEventListener('input',render); $('type').addEventListener('change',fields);
['close-editor','cancel-editor'].forEach(id=>$(id).addEventListener('click',()=>$('editor').close()));
$('editor').addEventListener('close',()=>{$('api-key').value=''; editing=null;});
['detect','models','inspect'].forEach(id=>$(id).addEventListener('click',previewAction));
$('toggle-key').addEventListener('click',()=>{const show=$('api-key').type==='password';$('api-key').type=show?'text':'password';$('toggle-key').textContent=show?'隐藏':'显示';$('toggle-key').setAttribute('aria-label',show?'隐藏输入的密钥':'显示输入的密钥');});
$('clear-key').addEventListener('change',()=>{if($('clear-key').checked)$('api-key').value='';});
$('api-key').addEventListener('input',()=>{if($('api-key').value)$('clear-key').checked=false;});
$('rows').addEventListener('click',event=>{
  const button=event.target.closest('button'); if(!button)return;
  if(button.dataset.edit)openEditor(button.dataset.edit);
  if(button.dataset.toggle){const c=connections.find(c=>c.id===button.dataset.toggle);c.enabled=!c.enabled;render();toast(`已${c.enabled?'启用':'停用'}`);}
  if(button.dataset.delete){deleting=connections.find(c=>c.id===button.dataset.delete);$('delete-description').textContent=`确定删除“${deleting.name}”？`;$('delete-dialog').showModal();}
});
$('cancel-delete').addEventListener('click',()=>$('delete-dialog').close());
$('confirm-delete').addEventListener('click',()=>{connections=connections.filter(c=>c.id!==deleting.id);deleting=null;$('delete-dialog').close();render();toast('已删除');});
$('connection-form').addEventListener('submit',event=>{
  event.preventDefault(); const type=$('type').value; const name=$('name').value.trim();
  if(!name){$('name').setCustomValidity('请填写连接名称');$('name').reportValidity();return;}
  if(type==='api') { const url=new URL($('base-url').value); if(!['http:','https:'].includes(url.protocol)){ $('form-feedback').textContent='Base URL 需要使用 http:// 或 https://。';$('form-feedback').hidden=false;return;} }
  const record={id:editing?.id||`preview-${Date.now()}`,name,type,enabled:$('enabled').checked};
  if(type==='api')Object.assign(record,{base:$('base-url').value.trim(),protocol:$('protocol').value,hasKey:Boolean($('api-key').value)||Boolean(editing?.hasKey&&!$('clear-key').checked)});
  else record.path=$('path').value.trim();
  if(type!=='dsh')Object.assign(record,{model:$('model').value.trim(),effort:$('effort').value.trim()});
  if(editing)connections=connections.map(c=>c.id===editing.id?record:c);else connections.push(record);
  $('editor').close(); render(); toast('已保存（刷新后重置）');
});
$('name').addEventListener('input',()=>$('name').setCustomValidity(''));
render();
