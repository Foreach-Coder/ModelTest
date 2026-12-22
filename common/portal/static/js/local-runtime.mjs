export class LocalRuntime {
  constructor(request, render) { this.request=request; this.render=render; this.version=0; this.path=''; this.state={kind:null,models:[],model:'',status:null,busy:false,error:''}; }
  emit() { this.render(this.state); }
  async select(kind, path='', model='') {
    ++this.version; this.path=path;
    this.state={kind,models:[],model,status:null,busy:false,error:''}; this.emit();
    if (['codex','dsh'].includes(kind)) await this.check(path);
  }
  invalidate(path) { ++this.version; this.path=path.trim(); this.state={...this.state,busy:false,status:null,models:[],error:''}; this.emit(); }
  async check(path=this.path) {
    this.path=path.trim(); const version=++this.version; const kind=this.state.kind;
    this.state={...this.state,busy:true,error:'',status:null,models:[]}; this.emit();
    try {
      const status=await this.request(`/common/runtime/${kind}/status`,{method:'POST',body:JSON.stringify({path:this.path})});
      if(version!==this.version) return;
      this.state.status=status; this.emit();
      if(status.available) await this.fetchModels(version);
    } catch(error) { if(version===this.version) this.state.error=error.message; }
    finally { if(version===this.version) {this.state.busy=false; this.emit();} }
  }
  async fetchModels(version) {
    const {models}=await this.request(`/common/runtime/${this.state.kind}/models`,{method:'POST',body:JSON.stringify({path:this.path})});
    if(version!==this.version) return;
    this.state.models=models;
    if(!this.state.model) this.state.model=(models.find(x=>x.is_default || x.isDefault || x.default) || models[0])?.id || '';
  }
  async refresh(model='') {
    if(!['codex','dsh'].includes(this.state.kind) || this.state.busy) return;
    this.state.model=model;
    if(this.state.kind==='dsh') return this.check();
    const version=++this.version; this.state.model=model; this.state.busy=true; this.state.error=''; this.emit();
    try { await this.fetchModels(version); }
    catch(error) { if(version===this.version) this.state.error=error.message; }
    finally { if(version===this.version) { this.state.busy=false; this.emit(); } }
  }
}

export function mountLocalRuntime(root, request, {model, models, desktop}) {
  const panel=document.createElement('div'); panel.className='local-runtime'; panel.hidden=true;
  const label=document.createElement('label'); label.className='field';
  const caption=document.createElement('span'); caption.textContent='程序路径';
  const path=document.createElement('input'); path.placeholder='自动检测'; path.setAttribute('aria-label','程序路径');
  const actions=document.createElement('div'); actions.className='toolbar';
  const auto=document.createElement('button'); auto.type='button'; auto.className='button'; auto.textContent='自动检测';
  const retry=document.createElement('button'); retry.type='button'; retry.className='button'; retry.textContent='重新检查';
  const status=document.createElement('p'); status.setAttribute('role','status');
  label.append(caption,path); actions.append(auto,retry); panel.append(label,actions,status); root.prepend(panel);
  const controller=new LocalRuntime(request,state=>{
    panel.hidden=!['codex','dsh'].includes(state.kind);
    auto.disabled=retry.disabled=state.busy;
    if(state.status?.path) path.value=state.status.path;
    const value=state.status;
    const source={manual:'手动路径',environment:'环境变量',desktop:'桌面版',install:'安装目录',path:'PATH'};
    status.textContent=state.busy?'检测中…':state.error || (value ? [value.available?'程序可用':'程序不可用',source[value.source] || value.source,value.version,value.authenticated===true?'已登录':null,value.credentials_present===true?'发现已保存凭据':value.credentials_present===false?'未发现已保存凭据':null,value.error].filter(Boolean).join(' · '):'');
    if(['codex','dsh'].includes(state.kind)) {
      models.replaceChildren(new Option('选择模型',''),...state.models.map(item=>new Option(item.label || item.id,item.id)));
      models.hidden=!state.models.length;
      if(state.model && !model.value.trim()) model.value=state.model;
    }
    if(state.kind==='dsh' && desktop) {const current=value?.model; desktop.textContent=current?.provider ? `提供方：${current.provider}` : state.busy ? '' : '请先在桌面版选择提供方和模型';}
  });
  path.addEventListener('input',()=>controller.invalidate(path.value));
  path.addEventListener('change',()=>controller.check(path.value));
  auto.onclick=()=>{path.value=''; controller.check('');};
  retry.onclick=()=>controller.check();
  models.addEventListener('change',()=>{if(models.value) model.value=models.value;});
  return {get path(){return controller.path;}, select:async(kind,override='',preferred='')=>{path.value=override; await controller.select(kind,override,preferred);}, refresh:()=>controller.refresh(model.value.trim()), dispose:()=>controller.select(null)};
}
