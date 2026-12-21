/* No private fields are used in public cards. All text uses textContent. */
(() => {
  'use strict';
  const labels={draft:'Rascunho',pending:'Pendente',extended:'Prorrogada',expired:'Vencida',resolved:'Resolvida',cancelled:'Cancelada'};
  const policy='As imagens e demais conteúdos de mídia vinculados a esta notificação permanecerão disponíveis durante seu período de vigência e por até 15 dias após sua resolução. Após esse período, serão removidos automaticamente, permanecendo disponível o histórico textual da notificação.';
  const date=value=>value ? new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'}).format(new Date(value)) : 'Não definido';
  const itemNumber=new Intl.NumberFormat('pt-BR',{maximumSignificantDigits:8});
  function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
  function button(text,fn){const b=el('button',text,'btn btn-ghost');b.type='button';b.addEventListener('click',fn);return b;}
  async function api(path,body){const r=await fetch(path,{credentials:'same-origin',headers:body?{'Content-Type':'application/json'}:{},method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||'Falha de comunicação');return j;}
  let admin=false,root,list,feedback,filters,offset=0,generation=0;
  const endpoint=()=>`/api/${admin?'admin':'public'}/moderation/notifications`;
  window.moderationOpen=async function(isAdmin){
    admin=isAdmin;offset=0;
    const page=isAdmin?'moderation-admin':'moderation';
    document.querySelectorAll('.page,.nav-item').forEach(n=>n.classList.remove('active'));
    document.getElementById('page-'+page).classList.add('active');
    document.querySelector(`.nav-item[data-page="${page}"]`)?.classList.add('active');
    if(typeof isMobileNav==='function'&&isMobileNav())closeSidebar();
    root=document.getElementById(isAdmin?'moderation-admin-root':'moderation-public-root');root.replaceChildren();root.className='moderation-shell';
    root.append(el('div','ARKLAND / MODERATION','moderation-kicker'),el('h1',isAdmin?'Notificações de Tribos':'Notificações Públicas de Tribos'),el('p',isAdmin?'Revise as coletas do jogo, publique orientações e acompanhe cada ocorrência.':'Transparência, orientação e acompanhamento das ocorrências administrativas. Consulta livre, sem login.','moderation-muted'));
    const bar=el('form',undefined,'moderation-filters');filters={};
    for(const [key,title] of [['tribe_name','Tribo'],['server_name','Servidor'],['map_name','Mapa']]){const label=el('label',title),input=el('input');input.placeholder='Todos';input.maxLength=200;label.append(input);bar.append(label);filters[key]=input;}
    const label=el('label','Status'),select=el('select');select.append(new Option('Todos',''));Object.entries(labels).filter(([k])=>admin||k!=='draft').forEach(([k,v])=>select.append(new Option(v,k)));label.append(select);bar.append(label);filters.status=select;
    const search=button('Filtrar',()=>{offset=0;load();});bar.append(search);bar.addEventListener('submit',e=>{e.preventDefault();offset=0;load();});
    feedback=el('p','','moderation-muted');feedback.setAttribute('role','status');list=el('div',undefined,'moderation-list');root.append(bar,feedback,list);
    const pager=el('div',undefined,'moderation-actions');pager.append(button('← Anteriores',()=>{offset=Math.max(0,offset-20);load();}),button('Próximas →',()=>{if(list.dataset.more==='true'){offset+=20;load();}}),button('Atualizar',load));root.append(pager,el('p',policy,'moderation-note'));
    if(admin)root.append(el('p','O horário de publicação indica quando a notificação entrou no site, não quando o jogador recebeu o aviso no jogo.','moderation-note'));
    await load();
  };
  async function load(){const current=++generation;feedback.textContent='Carregando notificações…';const params=new URLSearchParams({limit:'20',offset:String(offset)});Object.entries(filters).forEach(([k,n])=>{if(n.value)params.set(k,n.value);});try{const data=await api(endpoint()+'?'+params);if(current!==generation)return;list.replaceChildren();feedback.textContent=`${data.total} notificação(ões) • horários de Brasília`;list.dataset.more=String(offset+data.items.length<data.total);if(!data.items.length)list.append(el('div',admin?'Nenhuma coleta encontrada. Use /tribo no servidor configurado.':'Nenhuma notificação encontrada para os filtros selecionados.','moderation-empty'));data.items.forEach(item=>list.append(card(item)));}catch(e){if(current===generation){feedback.textContent=e.message;feedback.className='moderation-error';}}}
  function detail(parent,title,value){if(!value)return;parent.append(el('h3',title),el('div',value));}
  function itemSummaryMeta(snapshot){
    const properties=snapshot.properties||{};
    const format=value=>typeof value==='number'&&Number.isFinite(value)?itemNumber.format(value):'n/d';
    const meta=el('div',undefined,'itemreport-summary-meta');
    meta.append(
      el('span',`Capturado: ${format(snapshot.quantity)} un. / ${format(snapshot.stacks)} pilha(s)`),
      el('span',`Stack máx.: ${format(properties.max_quantity)}`),
      el('span',`Peso efetivo: ${format(properties.effective_unit_weight)} kg (base ${format(properties.base_unit_weight)} kg)`),
      el('span',`Cooldown: ${format(properties.minimum_use_interval)} s`),
    );
    return meta;
  }
  function card(item){const n=el('article',undefined,'moderation-card');n.dataset.status=item.status;n.append(el('span',labels[item.status]||item.status,'moderation-status'),el('h2',item.tribe_name),el('div',item.theme||'Aguardando preenchimento administrativo','moderation-theme'));
    const deadline=el('div',undefined,'moderation-deadline');deadline.append(el('small','Prazo para regularização'),el('span',date(item.deadline)));n.append(deadline);
    const d=el('div',undefined,'moderation-details');detail(d,'Localização',`${item.server_name} • ${item.map_name}\nLatitude ${item.latitude} / Longitude ${item.longitude}`);detail(d,'Proprietário',item.owner_name);detail(d,'Integrantes',item.member_names.join(', '));detail(d,'Observações',item.observations);detail(d,'Considerações',item.considerations);detail(d,'Providências administrativas',item.administrative_measures);detail(d,'Registro',`Coleta: ${date(item.collected_at)}\nPublicação: ${date(item.published_at)}`);if(item.resolved_at)detail(d,'Resolvida em',date(item.resolved_at));if(item.cancelled_at)detail(d,'Cancelada em',date(item.cancelled_at));
    if(item.extensions?.length)detail(d,'Prorrogações',item.extensions.map(e=>`${date(e.created_at)}: ${date(e.previous_deadline)} → ${date(e.deadline)}`).join('\n'));
    n.append(d);
    if(admin){const privateData=el('details'),summary=el('summary','Dados privados da coleta');privateData.append(summary,el('pre',JSON.stringify(item.snapshot,null,2),'moderation-private'));n.append(privateData);const actions=el('div',undefined,'moderation-actions');if(item.status==='draft'){actions.append(button('Editar rascunho',()=>editor(item,'edit')),button('Publicar',()=>editor(item,'publish')));}if(['pending','extended','expired'].includes(item.status))actions.append(button('Resolvido',()=>editor(item,'resolve')),button('Prorrogar',()=>editor(item,'extend')),button('Cancelar',()=>editor(item,'cancel')));actions.append(button('Histórico',()=>showHistory(item)));n.append(actions);}
    return n;}
  function dialog(title){const modal=el('dialog',undefined,'moderation-editor moderation-shell');modal.append(el('h2',title));modal.addEventListener('close',()=>modal.remove());document.body.append(modal);modal.showModal();return modal;}
  function field(form,name,title,value='',type='textarea',required=false){const label=el('label',title),input=el(type==='textarea'?'textarea':'input');if(type!=='textarea')input.type=type;input.name=name;input.value=value;input.required=required;input.maxLength=name==='theme'?200:4000;label.append(input);form.append(label);return input;}
  function editor(item,action){const titles={edit:'Editar rascunho',publish:'Publicar notificação',extend:'Prorrogar prazo',resolve:'Resolver ocorrência',cancel:'Cancelar notificação'};const modal=dialog(titles[action]),form=el('form');
    if(action==='edit'){field(form,'theme','Tema',item.theme,'text',true);field(form,'observations','Observações',item.observations);field(form,'considerations','Considerações',item.considerations);field(form,'deadline','Data-limite (até o fim do dia em Brasília)',item.deadline?new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(item.deadline)):'','date',true);}
    if(action==='extend')field(form,'deadline','Nova data-limite em Brasília','','date',true);
    if(action==='resolve')field(form,'administrative_measures','Providências administrativas'+(item.status==='expired'?' (obrigatório)':' (opcional)'),'','textarea',item.status==='expired');
    if(action==='publish')form.append(el('p','A notificação ficará disponível publicamente. Confira o tema e o prazo antes de confirmar.'));
    if(action==='cancel')form.append(el('p','Confirma o cancelamento? O registro e seu histórico serão preservados.'));
    const error=el('p','','moderation-error');error.setAttribute('role','alert');const actions=el('div',undefined,'moderation-actions'),save=el('button','Confirmar','btn btn-primary');save.type='submit';actions.append(save,button('Voltar',()=>modal.close()));form.append(error,actions);modal.append(form);
    form.addEventListener('submit',async e=>{e.preventDefault();save.disabled=true;try{const body={version:item.version,...Object.fromEntries(new FormData(form))};await api(`${endpoint()}/${item.id}/${action}`,body);modal.close();await load();}catch(err){error.textContent=err.message;}finally{save.disabled=false;}});
  }
  async function showHistory(item){const modal=dialog('Histórico administrativo');const content=el('div','Carregando…','moderation-details');modal.append(content,button('Fechar',()=>modal.close()));try{const data=await api(`${endpoint()}/${item.id}/history`);content.replaceChildren();data.items.forEach(e=>{content.append(el('h3',`${date(e.created_at)} • ${e.action}`),el('div',`Administrador: ${e.actor}`),el('pre',JSON.stringify(e.details,null,2),'moderation-private'));});}catch(e){content.textContent=e.message;}}
  function editItemAdjustment(report, refresh) {
    const modal = dialog('Ajustes do item');
    const form = el('form');
    const snapshot = report.snapshot;
    const current = snapshot.properties;
    const number = value => new Intl.NumberFormat('pt-BR', {maximumSignificantDigits: 8}).format(value);
    form.append(
      el('p', `${snapshot.item_name} • ${snapshot.server_name}`),
      el('p', `Coletado: pilha de ${current.max_quantity} • peso unitário ${number(current.effective_unit_weight)} • intervalo de ${number(current.minimum_use_interval)} s`, 'moderation-muted'),
      el('p', 'Deixe em branco o que não deseja alterar. Salvar o rascunho não altera o servidor.'),
    );
    const saved = report.adjustment || {};
    const fields = [
      ['stack', 'Limite da pilha', '1', '1', '2147483647'],
      ['stack_weight', 'Peso da pilha cheia', '0', 'any', '1000000000'],
      ['cooldown_seconds', 'Cooldown (segundos)', '0', 'any', '1000000000'],
    ];
    for (const [key, label, min, step, max] of fields) {
      const input = field(form, key, label, saved[key] ?? '', 'number');
      input.min = min;
      input.step = step;
      input.max = max;
    }
    const preview = el('p', '', 'moderation-note');
    preview.setAttribute('aria-live', 'polite');
    function updatePreview() {
      const data = new FormData(form);
      const stack = Number(data.get('stack') || current.max_quantity);
      const weight = data.get('stack_weight');
      const cooldown = data.get('cooldown_seconds');
      const unit = weight !== '' && stack > 0
        ? number(Number(weight) / stack) : 'sem alteração';
      preview.textContent = `Prévia: pilha de ${stack || 'limite desconhecido'} • peso por unidade: ${unit} • cooldown: ${cooldown === '' ? 'sem alteração' : number(Number(cooldown)) + ' s'}`;
    }
    form.append(preview);
    form.addEventListener('input', updatePreview);
    updatePreview();
    const error = el('p', '', 'moderation-error');
    error.setAttribute('role', 'alert');
    const submit = el('button', 'Salvar rascunho', 'btn btn-primary');
    submit.type = 'submit';
    form.append(error, submit, button('Voltar', () => modal.close()));
    modal.append(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      submit.disabled = true;
      try {
        const data = new FormData(form);
        const body = {version: report.version};
        for (const [key] of fields) {
          const value = data.get(key);
          body[key] = value === '' ? null : Number(value);
        }
        await api(`/api/admin/moderation/item-reports/${report.id}/adjust`, body);
        modal.close();
        await refresh();
      } catch (err) {
        error.textContent = err.message;
      } finally {
        submit.disabled = false;
      }
    });
  }

  const mapsApi = '/api/admin/moderation/item-maps';
  const itemKey = snapshot => snapshot.class_path.toLowerCase();
  function mapControls(maps, current, itemNames) {
    const panel = el('section', undefined, 'itemmap-panel');
    const feedback = el('div', '', 'itemmap-feedback');
    feedback.setAttribute('role', 'status');
    const heading = el('header', undefined, 'itemmap-heading');
    heading.append(el('h2', 'Regras por mapa'));
    panel.append(heading);
    if (!current) {
      heading.append(el('p', 'Selecione um mapa para ver suas regras.', 'moderation-muted'));
      return panel;
    }
    heading.append(el('p', maps.find(map => map.id === current).name, 'moderation-muted'));
    const multipleMaps = maps.length > 1;
    const items = el('fieldset'), destinations = el('fieldset');
    items.append(el('legend', 'Itens deste mapa'));
    destinations.append(el('legend', 'Mapas de destino'));
    const selected = section => [...section.querySelectorAll('input:checked')].map(input => input.value);
    function choice(section, value, title, attributes = []) {
      const row = el('div', undefined, 'itemmap-row');
      const name = el('strong', title, 'itemmap-name');
      name.title = value;
      {
        const label = el('label'), checkbox = el('input');
        checkbox.type = 'checkbox';
        checkbox.value = value;
        label.append(checkbox, name);
        row.append(label);
      }
      const values = el('div', undefined, 'itemmap-values');
      attributes.forEach(value => values.append(el('span', value)));
      row.append(values);
      section.append(row);
    }
    for (const map of maps.filter(map => map.id !== current)) choice(destinations, map.id, map.name);
    const actions = el('div', undefined, 'moderation-actions');
    const sync = button('Sincronizar seleção', () => operate('sync', selected(destinations)));
    const reload = button('Recarregar este mapa', () => operate('reload', [current]));
    const reloadAll = button('Recarregar todos', () => operate('reload', maps.map(map => map.id)));
    const remove = button('Remover selecionados deste mapa', () => operate('delete', [current]));
    const removeAll = button('Remover selecionados de todos os mapas', () => operate('delete', maps.map(map => map.id)));
    sync.disabled = remove.disabled = removeAll.disabled = true;
    actions.append(reload, remove);
    if (multipleMaps) actions.append(sync, reloadAll, removeAll);
    heading.append(actions);
    panel.append(items);
    if (multipleMaps) {
      panel.append(destinations, el('p', 'A sincronização substitui só as regras selecionadas. Recarregue os destinos para aplicar.', 'moderation-muted'));
    }
    panel.append(feedback);
    let busy = false;
    function updateActions() {
      sync.disabled = busy || !selected(items).length || !selected(destinations).length;
      remove.disabled = removeAll.disabled = busy || !selected(items).length;
      reload.disabled = reloadAll.disabled = busy;
    }
    panel.addEventListener('change', updateActions);
    async function operate(action, targets) {
      const classes = selected(items);
      if (action === 'delete' && !classes.length) {
        feedback.textContent = 'Marque pelo menos um item para remover.';
        return;
      }
      if (action === 'sync' && (!classes.length || !targets.length)) {
        feedback.textContent = 'Marque pelo menos um item e um mapa de destino.';
        return;
      }
      if (!confirm(action === 'sync'
        ? `Substituir ${classes.length} regra(s) em ${targets.length} mapa(s)?`
        : action === 'delete'
          ? `Remover ${classes.length} regra(s) de ${targets.length} mapa(s)? Recarregue os mapas depois para aplicar.`
          : `Recarregar o Moderation em ${targets.length} mapa(s)?`)) return;
      busy = true;
      updateActions();
      feedback.textContent = 'Operação em andamento…';
      try {
        const data = await api(`${mapsApi}/${action}`, {source: current, items: classes, targets});
        const results = el('ul');
        for (const result of data.results) {
          const name = maps.find(map => map.id === result.id)?.name ?? result.id;
          const message = result.ok
            ? (action === 'reload' ? 'recarregado' : action === 'delete' ? `${result.removed} regra(s) removida(s); recarregue para aplicar` : 'regras copiadas')
            : result.error;
          results.append(el('li', `${name}: ${message}`, result.ok ? 'itemmap-ok' : 'moderation-error'));
        }
        feedback.replaceChildren(results);
        if (action === 'delete' && data.results.some(result => result.id === current && result.ok)) {
          items.querySelectorAll('input:checked').forEach(input => input.closest('.itemmap-row').remove());
          if (!items.querySelector('.itemmap-row')) items.append(el('p', 'Nenhuma regra salva neste mapa.'));
        }
      } catch (error) {
        feedback.textContent = error.message;
      } finally {
        busy = false;
        updateActions();
      }
    }
    api(`${mapsApi}/${encodeURIComponent(current)}/rules`).then(data => {
      for (const rule of data.rules) {
        const name = itemNames.get(itemKey(rule)) || rule.class_path.split('.').at(-1)
          .replace(/^PrimalItem(?:Consumable|Resource|Structure|Armor|Weapon)?_/, '').replace(/_C$/, '').replaceAll('_', ' ');
        const attrs = [
          rule.stack == null ? null : `pilha ${rule.stack}`,
          rule.stack_weight == null ? null : `peso da pilha ${rule.stack_weight}`,
          rule.cooldown_seconds == null ? null : `cooldown ${rule.cooldown_seconds} s`,
        ].filter(Boolean);
        choice(items, rule.class_path, name, attrs);
      }
      if (!data.rules.length) items.append(el('p', 'Nenhuma regra salva neste mapa.'));
      updateActions();
    }).catch(error => { feedback.textContent = error.message; });
    return panel;
  }

  window.moderationItemsOpen=async function(){
    ++generation;
    document.querySelectorAll('.page,.nav-item').forEach(n=>n.classList.remove('active'));
    document.getElementById('page-moderation-items').classList.add('active');
    document.querySelector('.nav-item[data-page="moderation-items"]')?.classList.add('active');
    const target=document.getElementById('moderation-items-root');target.replaceChildren();target.className='moderation-shell';
    target.append(el('h1','ItemManager'));
    const toolbar=el('div',undefined,'itemreport-toolbar'),select=el('select'),mapSelect=el('select');
    const mapLabel=el('label','Servidor / mapa');
    mapLabel.append(mapSelect);
    const statusLabel = el('label', 'Status dos envios');
    statusLabel.append(select);
    select.append(new Option('Todos',''),new Option('Pendentes','pending'),new Option('Negados','denied'));
    toolbar.append(mapLabel,statusLabel,button('Atualizar',()=>refresh()));target.append(toolbar);
    const rulePanel=el('div');target.append(rulePanel);
    const section = el('section', undefined, 'itemreport-section');
    const header = el('header', undefined, 'itemreport-header');
    const status=el('p','','moderation-muted');status.setAttribute('role','status');
    const selectedIds = new Set(), groupBoxes = [];
    const deleteBtn = button('Excluir selecionados', () => removeReports({ids: [...selectedIds]}, `Excluir ${selectedIds.size} envio(s) selecionado(s)? Isso não pode ser desfeito.`));
    deleteBtn.disabled = true;
    const selectAll = button('Selecionar todos', () => {
      const all = groupBoxes.length && groupBoxes.every(({box}) => box.checked);
      groupBoxes.forEach(({box, ids}) => { box.checked = !all; ids.forEach(id => (all ? selectedIds.delete(id) : selectedIds.add(id))); });
      syncSelection();
    });
    const purgePf = button('Remover tudo Primal Fear', () => removeReports({primal_fear: true}, 'Excluir TODOS os envios de itens Primal Fear? Isso não pode ser desfeito.'));
    const tools = el('div', undefined, 'moderation-actions');
    tools.append(selectAll, deleteBtn, purgePf);
    header.append(el('h2', 'Envios da comunidade'), status, tools);
    function syncSelection() { deleteBtn.textContent = selectedIds.size ? `Excluir selecionados (${selectedIds.size})` : 'Excluir selecionados'; deleteBtn.disabled = !selectedIds.size; }
    async function removeReports(body, question) {
      if (!confirm(question)) return;
      status.className = 'moderation-muted'; status.textContent = 'Excluindo…';
      try {
        const data = await api('/api/admin/moderation/item-reports-delete', body);
        selectedIds.clear();
        if (await refresh()) status.textContent = `${data.deleted} envio(s) excluído(s).`;
      } catch (err) { status.textContent = err.message; status.className = 'moderation-error'; }
    }
    const result=el('div',undefined,'itemreport-list');
    let pages = 1;
    const more = button('Carregar envios anteriores', async () => {
      pages++;
      if (!await refresh()) pages--;
    });
    more.hidden = true;
    section.append(header, result, more);
    target.append(section);
    const expandedItems = new Set(), expandedReports = new Set();
    select.addEventListener('change',()=>refresh());
    mapSelect.addEventListener('change',()=>refresh());
    let sequence = 0;
    async function refresh(){const latest=++sequence;status.className='moderation-muted';status.textContent='Carregando…';more.disabled=true;try{
      const data=await api('/api/admin/moderation/item-reports');
      for (let page = 1; page < pages && data.has_more && latest === sequence; page++) {
        const next = await api(`/api/admin/moderation/item-reports?offset=${page * 100}`);
        const seen = new Set(data.items.map(item => item.id));
        data.items.push(...next.items.filter(item => !seen.has(item.id)));
        data.has_more = next.has_more;
      }
      if(latest!==sequence)return true;
      more.hidden = !data.has_more;
      const configuredMaps=data.maps || [];
      const maps=configuredMaps.map(map=>({
        id:map.id,
        name:map.name,
        aliases:new Set([map.id,...(map.aliases || [])]),
      }));
      const mapsById=new Map();
      for (const map of maps) for (const alias of map.aliases) mapsById.set(alias,map);
      const normalizeMapName = name => String(name || '').trim().replace(/\s+/g, ' ').toLowerCase();
      function mapForReport(snapshot) {
        const configuredMap = mapsById.get(snapshot.server_id);
        if (configuredMap) return configuredMap;
        const reportName = normalizeMapName(snapshot.server_name);
        if (!reportName) return undefined;
        const matches = maps.filter(map => normalizeMapName(map.name) === reportName);
        return matches.length === 1 ? matches[0] : undefined;
      }
      const previous=mapSelect.value;
      mapSelect.replaceChildren(new Option('Todos os mapas',''),...maps.map(map=>new Option(map.name,map.id)));
      mapSelect.value=mapsById.get(previous)?.id || '';
      const itemNames = new Map(data.items.map(({snapshot}) => [itemKey(snapshot), snapshot.item_name]));
      rulePanel.replaceChildren(mapControls(maps,mapSelect.value,itemNames));
      result.replaceChildren();groupBoxes.length=0;for(const id of [...selectedIds])if(!data.items.some(r=>r.id===id))selectedIds.delete(id);syncSelection();const rows=data.items.filter(r=>(!select.value||r.status===select.value)); if(!rows.length)result.append(el('div','Nenhum relatório neste filtro. Use /item no servidor de testes.','moderation-empty'));
      const groups = new Map();
      for (const report of rows) {
        const key = itemKey(report.snapshot);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(report);
      }
      for (const [key, reports] of groups) {
        const {item_name, class_path} = reports[0].snapshot;
        const pending = reports.filter(report => report.status === 'pending').length;
        const card = el('article', undefined, 'itemreport-card');
        const group = el('details');
        group.dataset.item = key;
        group.open = expandedItems.has(key);
        group.addEventListener('toggle', () => {
          if (group.open) expandedItems.add(key);
          else expandedItems.delete(key);
        });
        const summary = el('summary', undefined, 'itemreport-summary');
        const title = el('div');
        title.append(el('h3', item_name), el('span', `Último envio: ${date(reports[0].created_at)}`, 'moderation-muted'), itemSummaryMeta(reports[0].snapshot));
        const counts = el('span', undefined, 'itemreport-counts');
        counts.append(el('span', `${reports.length} ${reports.length === 1 ? 'envio' : 'envios'}`));
        if (pending) counts.append(el('span', `${pending} ${pending === 1 ? 'pendente' : 'pendentes'}`, 'itemreport-pending'));
        summary.append(title, counts);
        const pick = el('label', undefined, 'itemreport-pick'), box = el('input');
        box.type = 'checkbox';
        box.setAttribute('aria-label', `Selecionar ${item_name}`);
        const ids = reports.map(report => report.id);
        box.checked = ids.every(id => selectedIds.has(id));
        box.addEventListener('change', () => { ids.forEach(id => (box.checked ? selectedIds.add(id) : selectedIds.delete(id))); syncSelection(); });
        pick.append(box);
        groupBoxes.push({box, ids});
        const entries = el('div', undefined, 'itemreport-entries');
        const blueprint = el('details', undefined, 'itemreport-blueprint');
        blueprint.append(el('summary', 'Classe do item'), el('code', class_path));
        entries.append(blueprint);
        for (const report of reports) entries.append(reportEntry(report, mapForReport(report.snapshot)));
        group.append(summary, entries);
        card.append(pick, group);
        card.style.display = 'flex';
        card.style.alignItems = 'flex-start';
        group.style.flex = '1';
        pick.style.padding = '1.1rem 0 0 1rem';
        result.append(card);
      }
      status.textContent = `${groups.size} item(ns) · ${rows.length} envio(s)`;
      return true;
    } catch (error) {
      if (latest !== sequence) return true;
      status.textContent = error.message;
      status.className = 'moderation-error';
      return false;
    } finally {
      if (latest === sequence) more.disabled = false;
    }}

    function reportEntry(report, map) {
      const s = report.snapshot;
      const entry = el('details', undefined, 'itemreport-entry');
      entry.open = expandedReports.has(report.id);
      entry.addEventListener('toggle', () => {
        if (entry.open) expandedReports.add(report.id);
        else expandedReports.delete(report.id);
      });
      const heading = el('summary', undefined, 'itemreport-entry-summary');
      const who = el('div');
      who.append(el('strong', s.player_name), el('span', `${s.server_name} · ${date(report.created_at)}`, 'moderation-muted'));
      const state = el('span', report.status === 'pending' ? 'Pendente' : 'Negado', 'itemreport-state');
      heading.append(who, state, el('span', s.description, 'itemreport-excerpt'));
      const d = el('div', undefined, 'itemreport-detail moderation-details');
      detail(d, 'Mensagem', s.description);
      detail(d, 'Origem', `${s.server_name} • ${s.map_name}\n${date(report.created_at)}`);
      detail(d, 'Jogador', `${s.player_name} • ${s.steam_id} • ID ${s.player_id}`);
      detail(d, 'Inventário', `${s.quantity} unidade(s) • ${s.stacks} pilha(s)${s.is_blueprint ? ' • Diagrama' : ''}`);
      const technical = el('details');
      technical.append(el('summary', 'Propriedades coletadas'), el('pre', JSON.stringify(s.properties, null, 2), 'moderation-private'));
      d.append(technical);
      const actions = el('div', undefined, 'moderation-actions');
      actions.append(button(report.status==='pending'?'Negar':'Resgatar relatório',()=>{const modal=dialog(report.status==='pending'?'Negar relatório':'Resgatar relatório'),form=el('form');field(form,'note','Considerações administrativas');const error=el('p','','moderation-error'),submit=el('button','Confirmar','btn btn-primary');submit.type='submit';form.append(error,submit,button('Voltar',()=>modal.close()));modal.append(form);form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{await api(`/api/admin/moderation/item-reports/${report.id}/${report.status==='pending'?'deny':'recover'}`,{version:report.version,note:new FormData(form).get('note')});modal.close();refresh();}catch(err){error.textContent=err.message;}finally{submit.disabled=false;}});}));
      if (report.adjustment) {
        const a = report.adjustment;
        const unchanged = 'Sem alteração';
        detail(d, 'Rascunho — não aplicado', [
          `Limite da pilha: ${a.stack ?? unchanged}`,
          `Peso da pilha cheia: ${a.stack_weight ?? unchanged}`,
          `Peso por unidade (estimativa): ${a.unit_weight_preview ?? unchanged}`,
          `Cooldown em segundos: ${a.cooldown_seconds ?? unchanged}`,
        ].join('\n'));
      }
      if (report.status === 'pending') actions.append(button('Ajustar item', () => editItemAdjustment(report, refresh)));
      if (report.status === 'pending' && report.adjustment) {
        try {
          const publishButton = button('Salvar regra neste mapa', async () => {
            if (!map || !confirm(`Salvar o ajuste de ${s.item_name} em ${map.name}?`)) return;
            publishButton.disabled = true;
            status.textContent = 'Salvando regra do mapa…';
            try {
              await api(`/api/admin/moderation/item-reports/${report.id}/save-map-rule`, {version: report.version});
              mapSelect.value = map.id;
              if (await refresh()) status.textContent = 'Regra salva. Recarregue o Moderation para aplicar.';
            } catch (err) {
              status.textContent = err.message;
            } finally {
              publishButton.disabled = false;
            }
          });
          publishButton.disabled = !map;
          const allButton = button('Salvar regra em todos os mapas', async () => {
            if (!confirm(`Salvar o ajuste de ${s.item_name} em TODOS os mapas?`)) return;
            allButton.disabled = true;
            status.textContent = 'Salvando regra em todos os mapas…';
            try {
              const data = await api(`/api/admin/moderation/item-reports/${report.id}/save-all-maps-rule`, {version: report.version});
              const failed = data.results.filter(r => !r.ok);
              await refresh();
              status.textContent = failed.length
                ? `Regra salva em ${data.results.length - failed.length} mapa(s); falhou em: ${failed.map(r => `${r.id} (${r.error})`).join('; ')}`
                : 'Regra salva em todos os mapas. Use "Recarregar todos" no Moderation para aplicar.';
            } catch (err) {
              status.textContent = err.message;
            } finally {
              allButton.disabled = false;
            }
          });
          actions.append(publishButton, allButton);
          if (!map) {
            d.append(el('p', 'O mapa de origem deste envio precisa estar associado a um mapa do ItemManager para salvar a regra.', 'moderation-muted'));
          }
        } catch (err) {
          console.error('Erro ao criar botão "Salvar regra neste mapa":', err);
          // Fallback: cria botão simples sem handler complexo
          const fallbackBtn = el('button', 'Salvar regra neste mapa', 'btn btn-ghost');
          fallbackBtn.type = 'button';
          fallbackBtn.disabled = !map;
          fallbackBtn.title = 'Erro ao inicializar botão completo. Recarregue a página.';
          actions.append(fallbackBtn);
        }
      }
      if (report.adjustment) actions.append(button('Exportar regra de teste', () => {
        const {stack, stack_weight, cooldown_seconds} = report.adjustment;
        const rule = {class_path: s.class_path, stack, stack_weight, cooldown_seconds};
        const file = new Blob([JSON.stringify([rule], null, 2) + '\n'], {type: 'application/json'});
        const url = URL.createObjectURL(file);
        const link = el('a');
        link.href = url;
        link.download = 'item_attributes.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }));
      actions.append(button('Histórico', () => { admin = true; showHistory(report); }));
      d.append(actions);
      entry.append(heading, d);
      return entry;
    }
    await refresh();
  };
})();
