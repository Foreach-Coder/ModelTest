export async function requestJSON(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { 'Content-Type': 'application/json', ...options.headers } });
  if (response.status === 204) return null;
  let data;
  try { data = await response.json(); } catch { const error = new Error(`响应格式无效（HTTP ${response.status}）`); error.status = response.status; throw error; }
  if (!response.ok) { const error = new Error(data.error || `请求失败（HTTP ${response.status}）`); error.status = response.status; error.details = data; throw error; }
  return data;
}
export async function loadConnections(select, { selected = '', type = null, onChange = null } = {}) {
  const { connections } = await requestJSON('/common/connections/api');
  const available = connections.filter(item => item.enabled && (!type || item.type === type));
  select.replaceChildren(new Option('选择连接', ''));
  for (const item of available) select.add(new Option(item.name, item.id));
  select.value = available.some(item => item.id === selected) ? selected : '';
  if (onChange) select.onchange = () => onChange(available.find(item => item.id === select.value) || null);
  return available;
}
export const connectionModels = id => requestJSON(`/common/connections/api/${encodeURIComponent(id)}/models`, { method: 'POST' });
export const inspectConnection = id => requestJSON(`/common/connections/api/${encodeURIComponent(id)}/inspect`, { method: 'POST' });
