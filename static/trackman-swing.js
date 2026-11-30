import {isNumber, summary, convert, unitLabel, paired, correlation, filterRows, grouped, sortRows, csvCell, unpackDataset, compareClubs, holeCoverage} from './trackman-swing-math.js?v=2.1.13';

import {createShotMap} from './trackman-shot-map.js?v=2.1.13';

const root = document.querySelector('[data-swing-app]');
if (root) boot();
function boot() {
  const $ = id => document.getElementById(id);
  const el = (tag, text, className) => {const node = document.createElement(tag); if (text != null) node.textContent = text; if (className) node.className = className; return node;};
  const button = (text, action, className) => {const node = el('button', text, className); node.type = 'button'; node.addEventListener('click', action); return node;};
  const unique = values => [...new Set(values)].sort((a,b) => String(a).localeCompare(String(b), 'nb', {numeric:true}));
  const clubLabel = name => ((units.language==='en'?{PitchingWedge:'Pitching Wedge',SandWedge:'Sand Wedge',LobWedge:'Lob Wedge',GapWedge:'Gap Wedge',ApproachWedge:'Approach Wedge'}:{PitchingWedge:'Pitchingwedge',SandWedge:'Sandwedge',LobWedge:'Lobwedge'})[name] ?? name.replace(/^(\d+)Iron$/, data?.field_language==='en'?'$1-iron':'$1-jern').replace(/^(\d+)Wood$/, '$1-wood').replace(/^(\d+)Hybrid$/, '$1-hybrid').replace(/^(\d+)Wedge$/, '$1° wedge'));
  const palette = ['#254f78','#147b78','#b35824','#795aa0','#70851a','#b44868','#447ca8','#84643c'];
  let data, roundMap, metricMap, contextMap, page = 0, selectedColumns = [], sortKey = '', sortDirection = 'desc', units = {speed:'mph', distance:'m'}, filtered = [], physical = [], detailSequence = 0;
  const bindings = {approach:'filter-approach', round:'filter-round', club:'filter-club', kind:'filter-kind', environment:'filter-environment', scope:'filter-scope', hole:'filter-hole', lie:'filter-lie', view:'filter-view', result:'filter-result', from:'filter-from', to:'filter-to'};
  const defaults = {approach:'all', round:'', club:'', kind:'no-putter', environment:'', scope:'individual', hole:'', lie:'', view:'shots', result:'', from:'', to:''};
  const queryNames = {approach:'approach', round:'round_id',kind:'kind',club:'club',environment:'environment',scope:'scope',hole:'hole',lie:'lie',view:'view',result:'result',from:'from',to:'to'};
  const defaultColumns = ['shot.total','measurement.carry','measurement.clubSpeed','measurement.ballSpeed','measurement.spinRate','measurement.smashFactor'];
  let bound = false, savedLanguage = $('field-language').value;
  const shotMap=createShotMap($('detail-map'),$('detail-map-status'),root.dataset.mapTileUrl);
  $('field-language').addEventListener('change',saveLanguage);
  $('swing-retry').addEventListener('click', load);
  load();

  async function load() {
    $('swing-status').hidden = false; $('swing-status').textContent = 'Leser dine registrerte slag …'; $('swing-retry').hidden = true;
    try {
      const response = await fetch(root.dataset.url, {credentials:'same-origin',cache:'no-store'});
      if (!response.ok || response.redirected || !response.headers.get('Content-Type')?.includes('application/json')) throw new Error('load');
      data = unpackDataset(await response.json());
      savedLanguage=data.field_language; $('field-language').value=savedLanguage;
      roundMap = new Map(data.rounds.map(r => [r.id,r])); metricMap = new Map(data.metrics.map(m => [m.key,m])); contextMap = new Map(data.context_fields.map(f=>[f.key,f]));
      $('archive-summary').textContent = `${data.totals.rounds} runder · ${data.totals.events.toLocaleString('nb-NO')} hendelser · ${data.metrics.length} målefelt`;
      if (!data.events.length) { $('swing-status').textContent = 'Ingen slagdata i de importerte golfrundene ennå. Sjekk TrackMan-arkivet og datadekningen.'; return; }
      initialize(); restore();
      if (!bound) {bind(); bound = true;}
      $('swing-content').hidden = false; $('swing-status').hidden = true;
      update(false);
      await openLinkedShot();
    } catch { $('swing-status').textContent = 'Kunne ikke lese svingdata. Kontroller at du er logget inn, og prøv igjen.'; $('swing-retry').hidden = false; }
  }
  function option(select, value, text) {const node = el('option', text); node.value = value; select.append(node);}
  function setChoices(id, choices, first) {const select = $(id); select.replaceChildren(); if (first) option(select,'',first); for (const [value,label] of choices) option(select,String(value),label);}
  function dateLabel(round) {
    if (!round?.date) return 'Ukjent dato';
    const date = new Date(round.date); return Number.isNaN(date.valueOf()) ? 'Ukjent dato' : new Intl.DateTimeFormat('nb-NO',{day:'2-digit',month:'short',year:'numeric'}).format(date);
  }
  function roundLabel(round) {return `${dateLabel(round)} · ${round.course}${round.scope === 'team' ? ' · Lagspill' : ''}`;}
  function metricLabel(metric, short=false) {const unit = unitLabel(metric, units); return `${short?(metric.short_label??metric.label):metric.label}${unit ? ' · '+unit : ''}`;}
  function metricSelect(id) {
    const select = $(id), previous = select.value; select.replaceChildren(); const groups = new Map();
    for (const metric of data.metrics) {
      if (!groups.has(metric.group)) {const group = el('optgroup'); group.label = metric.group; groups.set(metric.group,group); select.append(group);}
      option(groups.get(metric.group),metric.key,metricLabel(metric));
    }
    if (metricMap.has(previous)) select.value = previous;
  }
  function initialize() {
    setChoices('filter-round',data.rounds.map(r=>[r.id,roundLabel(r)]),'Alle TrackMan-runder');
    setChoices('filter-club',unique(data.events.map(e=>e.club)).sort(compareClubs).map(v=>[v,clubLabel(v)]),'Alle køller');
    setChoices('filter-hole',unique(data.events.map(e=>e.hole).filter(v=>v!=null)).map(v=>[v,`Hull ${v}`]),'Alle hull');
    setChoices('filter-lie',unique(data.events.map(e=>e.lie)).map(v=>[v,v]),'Alle leier');
    const resultNames = new Map(data.events.map(e=>[e.result,e.event_label]));
    setChoices('filter-result',unique(data.events.map(e=>e.result)).map(v=>[v,resultNames.get(v)]),'Alle hendelser');
    for (const id of ['primary-metric','chart-x','chart-y']) metricSelect(id);
    selectedColumns = defaultColumns.filter(key=>metricMap.has(key));
    $('primary-metric').value = metricMap.has('measurement.carry') ? 'measurement.carry' : data.metrics[0]?.key ?? '';
    $('chart-x').value = metricMap.has('measurement.carrySide') ? 'measurement.carrySide' : data.metrics[0]?.key ?? '';
    $('chart-y').value = $('primary-metric').value;
    drawColumnPicker();
  }
  function assignControl(id, value) {const node=$(id); if (node.tagName === 'SELECT') {if ([...node.options].some(o=>o.value===value)) node.value=value;} else node.value=value;}
  function restore() {
    const params = new URL(location.href).searchParams;
    for (const [key,id] of Object.entries(bindings)) assignControl(id, params.get(queryNames[key]) ?? defaults[key]);
    assignControl('speed-unit', params.get('speed') ?? 'mph'); assignControl('distance-unit',params.get('distance') ?? 'm');
    units = {speed:$('speed-unit').value,distance:$('distance-unit').value,language:data.field_language};
    $('carry-unit').textContent=units.distance;
    const chosen=roundMap.get(Number($('filter-round').value));
    if(chosen&&!params.has('scope'))$('filter-scope').value=chosen.scope;
    if($('filter-club').value==='Putter'&&!params.has('kind'))$('filter-kind').value='putter';
    $('filter-rehits').checked = params.get('rehits') !== '0';
    $('filter-carry').value = params.get('min_carry') ?? '';
    for (const [param,id] of [['metric','primary-metric'],['x','chart-x'],['y','chart-y']]) if(metricMap.has(params.get(param))) $(id).value=params.get(param);
    if (params.has('columns')) selectedColumns=params.get('columns').split(',').filter(k=>metricMap.has(k));
    for(const id of ['primary-metric','chart-x','chart-y']) metricSelect(id);
    drawColumnPicker();
  }
  function readFilters() {
    const result=Object.fromEntries(Object.entries(bindings).map(([key,id])=>[key,$(id).value]));
    result.rehits=$('filter-rehits').checked;
    const raw=$('filter-carry').value.trim(), n=raw===''?null:Number(raw);
    result.minCarry=isNumber(n)&&n>=0 ? n*(units.distance==='yd'?.9144:1) : null;
    return result;
  }
  function saveUrl() {
    const url=new URL(location.href),filters=readFilters();
    for(const [key,name] of Object.entries(queryNames)){url.searchParams.delete(name); if(filters[key]!==defaults[key]) url.searchParams.set(name,filters[key]);}
    for(const [key,value,def] of [['speed',units.speed,'mph'],['distance',units.distance,'m'],['metric',$('primary-metric').value,'measurement.carry'],['x',$('chart-x').value,'measurement.carrySide'],['y',$('chart-y').value,'measurement.carry'],['rehits',$('filter-rehits').checked?'1':'0','1'],['min_carry',$('filter-carry').value,'']]){
      url.searchParams.delete(key);if(value!==def)url.searchParams.set(key,value);
    }
    url.searchParams.delete('columns'); if(selectedColumns.join(',')!==defaultColumns.filter(k=>metricMap.has(k)).join(','))url.searchParams.set('columns',selectedColumns.join(','));
    history.replaceState(null,'',url);
  }
  function bind() {
    for(const id of Object.values(bindings)) $(id).addEventListener('change',()=>{
      if(id==='filter-club' && $('filter-club').value==='Putter') $('filter-kind').value='putter';
      if(id==='filter-kind' && $('filter-kind').value==='no-putter' && $('filter-club').value==='Putter') $('filter-club').value='';
      if(id==='filter-result' && $('filter-result').value && !['NormalShot','HoleOut','Rehit'].includes($('filter-result').value)) $('filter-view').value='events';
      if(id==='filter-view' && $('filter-view').value==='shots' && !['','NormalShot','HoleOut','Rehit'].includes($('filter-result').value)) $('filter-result').value='';
      page=0; update();
    });
    for(const id of ['filter-carry','filter-rehits','primary-metric','chart-x','chart-y','group-by']) $(id).addEventListener('change',()=>{page=0;update();});
    for(const id of ['speed-unit','distance-unit']) $(id).addEventListener('change',()=>{
      const old=units.distance, raw=$('filter-carry').value.trim();
      units={speed:$('speed-unit').value,distance:$('distance-unit').value,language:data.field_language};
      if(raw!=='' && old!==units.distance && Number.isFinite(Number(raw))) $('filter-carry').value=(Number(raw)*(old==='yd'?.9144:1)/(units.distance==='yd'?.9144:1)).toFixed(2);
      for(const select of ['primary-metric','chart-x','chart-y']) metricSelect(select);
      $('carry-unit').textContent=units.distance; drawColumnPicker(); update();
    });
    $('reset-filters').addEventListener('click',()=>{for(const [key,id]of Object.entries(bindings))$(id).value=defaults[key];$('filter-rehits').checked=true;$('filter-carry').value='';page=0;sortKey='';update();});
    $('page-prev').addEventListener('click',()=>{page=Math.max(0,page-1);drawShots();});
    $('page-next').addEventListener('click',()=>{page++;drawShots();});
    $('field-search').addEventListener('input',drawDictionary);
    $('show-context').addEventListener('change',drawDictionary);
    $('export-csv').addEventListener('click',exportCsv);
    $('explore-approach').addEventListener('click',()=>{
      $('filter-approach').value='regulation';$('filter-kind').value='no-putter';$('filter-club').value='';$('filter-view').value='shots';
      if(metricMap.has('derived.regulationProximity'))$('primary-metric').value='derived.regulationProximity';
      if(metricMap.has('derived.distanceToPinBefore'))$('chart-x').value='derived.distanceToPinBefore';
      if(metricMap.has('derived.distanceToPinAfter'))$('chart-y').value='derived.distanceToPinAfter';
      selectedColumns=['derived.distanceToPinBefore','derived.distanceToPinAfter','shot.total',...defaultColumns.filter(k=>k!=='shot.total')].filter(k=>metricMap.has(k));drawColumnPicker();page=0;update();
    });
    $('close-detail').addEventListener('click',()=>$('shot-dialog').close());
    $('shot-dialog').addEventListener('close',()=>{detailSequence++;shotMap.reset();const url=new URL(location.href);url.searchParams.delete('shot');history.replaceState(null,'',url);});
    $('shot-dialog').addEventListener('click',event=>{if(event.target===$('shot-dialog')){const box=event.target.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom) event.target.close();}});
    for(const node of root.querySelectorAll('[data-preset]'))node.addEventListener('click',()=>{
      const presets={dispersion:['measurement.carrySide','measurement.carry'],impact:['measurement.impactOffset','measurement.impactHeight'],speed:['measurement.clubSpeed','measurement.carry'],delivery:['measurement.clubPath','measurement.faceToPath']};
      const [x,y]=presets[node.dataset.preset]; if(metricMap.has(x)&&metricMap.has(y)){$('chart-x').value=x;$('chart-y').value=y;update();}
    });
    let timer;window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>{drawScatter();drawTrend();},120);});
    window.addEventListener('popstate',()=>{restore();page=0;update(false);});
    window.addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
  }
  function format(value, metric, digits) {
    if(!isNumber(value))return '—';
    const places=digits??(metric?.unit==='spin'||metric?.unit==='count'?0:metric?.unit==='ratio'?2:1);
    return Math.abs(value)>=1e8 ? value.toExponential(2) : new Intl.NumberFormat('nb-NO',{minimumFractionDigits:places,maximumFractionDigits:places}).format(value);
  }
  function valuesFor(rows,key) {const metric=metricMap.get(key);return metric?rows.map(r=>convert(r.values[key],metric,units)):[];}
  function update(save=true) {
    const filters=readFilters();filtered=filterRows(data.events,roundMap,filters);physical=filtered.filter(row=>row.eligible);
    if(filters.from&&filters.to&&filters.from>filters.to){filtered=[];physical=[];}
    const roundCount=new Set(filtered.map(r=>r.round_id)).size;
    $('selection-note').textContent=`${physical.length.toLocaleString('nb-NO')} fysiske slag i ${roundCount} runder${filters.view==='events'?` · ${filtered.length} registrerte hendelser`:''}. Snitt bruker kun fysiske slag med verdi i det aktuelle feltet.${filters.club?'':' Velg gjerne én kølle før du sammenligner.'}${filters.from&&filters.to&&filters.from>filters.to?' Fra-dato må være før til-dato.':''}`;
    $('scope-warning').hidden=!(filtered.some(row=>roundMap.get(row.round_id).scope!=='individual')||(filters.round&&roundMap.get(Number(filters.round))?.scope!=='individual'));
    const metric=metricMap.get($('primary-metric').value);
    $('metric-description').textContent=metric?`${metric.description} Original enhet: ${metric.raw_unit||'forholdstall'}.`:'';
    $('comparison-metric').textContent=metric?metricLabel(metric):'Ingen målefelt';
    drawApproaches();drawHoleCoverage();drawKpis();drawScatter();drawTrend();drawComparison();drawShots();drawDictionary();
    $('export-csv').disabled=!filtered.length;
    if(save)saveUrl();
  }
  function drawHoleCoverage() {
    const round=roundMap.get(Number($('filter-round').value)),note=$('hole-coverage-note'),section=$('round-hole-section'),body=$('round-hole-table').tBodies[0];
    const allShots=$('all-round-shots');allShots.hidden=!round;
    if(round)allShots.href=root.dataset.roundBase+round.id+'/shots';
    body.replaceChildren();note.hidden=!round;section.hidden=!round;if(!round){note.textContent='';return;}
    const coverage=holeCoverage(round,data.events,filtered),label=hole=>`${hole.number}${hole.phase==='playoff'?' · omspill':''}${hole.par!=null?` (par ${hole.par})`:''}`;
    const absent=coverage.holes.filter(h=>h.count===0),club=$('filter-club').value;
    const count=$('filter-view').value==='events'?'hendelser':'slag';
    note.textContent=`${club?clubLabel(club)+': ':''}${filtered.length} ${count} på ${coverage.matched} av ${coverage.total} registrerte hull i runden.${absent.length?` Uten treff med disse filtrene: hull ${absent.map(label).join(', ')}.`:''}${coverage.unplaced?` ${coverage.unplaced} hendelser mangler hullnummer.`:''}`;
    for(const hole of coverage.holes){const row=el('tr');row.append(el('td',`${hole.number}${hole.phase==='playoff'?' · omspill':''}`),el('td',hole.par??'—'),el('td',hole.first?clubLabel(hole.first.club):'Ikke registrert'),el('td',String(hole.count)));body.append(row);}
  }
  function drawKpis() {
    const keys=['derived.regulationProximity','measurement.carry','shot.total','measurement.clubSpeed','measurement.ballSpeed','measurement.spinRate','measurement.smashFactor','measurement.attackAngle','measurement.faceToPath'].filter(k=>metricMap.has(k));
    const container=$('swing-kpis');container.replaceChildren();
    for(const key of keys){const metric=metricMap.get(key),stat=summary(valuesFor(physical,key));
      const card=button('',()=>{$('primary-metric').value=key;update();},'swing-kpi');card.setAttribute('aria-pressed',String($('primary-metric').value===key));
      card.append(el('span',metric.label,'swing-kpi-name'));const value=el('strong',format(stat.mean,metric));value.append(el('span',unitLabel(metric,units),'swing-kpi-unit'));card.append(value);
      card.append(el('small',`n = ${stat.n} · spredning ${format(stat.sd,metric)}`));container.append(card);
    }
  }
  function svgNode(tag,attributes={},text){const node=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [key,value]of Object.entries(attributes))node.setAttribute(key,String(value));if(text!=null)node.textContent=text;return node;}
  function extent(values, zero=false) {
    let lo=Infinity,hi=-Infinity;for(const value of values){lo=Math.min(lo,value);hi=Math.max(hi,value);}if(zero){lo=Math.min(0,lo);hi=Math.max(0,hi);}
    const pad=(hi-lo||Math.max(Math.abs(hi)*.1,1))*.08;return[lo-pad,hi+pad];
  }
  function metricExtent(values,metric,zero=false){const bounds=extent(values,zero);if(metric?.derived&&metric.unit==='distance')bounds[0]=Math.max(0,bounds[0]);return bounds;}
  function chartBase(svg,xBounds,yBounds,xTitle,yTitle,xMetric,yMetric){
    svg.replaceChildren();const width=Math.max(300,svg.parentElement.clientWidth),height=320,left=62,right=18,top=22,bottom=65;
    svg.setAttribute('viewBox',`0 0 ${width} ${height}`);
    const x=v=>left+(v-xBounds[0])/(xBounds[1]-xBounds[0])*(width-left-right),y=v=>height-bottom-(v-yBounds[0])/(yBounds[1]-yBounds[0])*(height-top-bottom);
    for(let i=0;i<=4;i++){const yVal=yBounds[0]+i*(yBounds[1]-yBounds[0])/4;svg.append(svgNode('line',{x1:left,x2:width-right,y1:y(yVal),y2:y(yVal),class:'swing-grid-line'}));svg.append(svgNode('text',{x:left-9,y:y(yVal)+4,'text-anchor':'end'},format(yVal,yMetric)));
      if(xMetric){const xVal=xBounds[0]+i*(xBounds[1]-xBounds[0])/4;svg.append(svgNode('text',{x:x(xVal),y:height-bottom+22,'text-anchor':'middle'},format(xVal,xMetric)));}}
    if(xBounds[0]<=0&&xBounds[1]>=0)svg.append(svgNode('line',{x1:x(0),x2:x(0),y1:top,y2:height-bottom,class:'swing-zero'}));
    const short=(text,max)=>text.length>max?text.slice(0,max-1)+'…':text;
    svg.append(svgNode('text',{x:(width+left-right)/2,y:height-13,'text-anchor':'middle',class:'swing-axis-title'},short(xTitle,Math.floor(width/7))));
    svg.append(svgNode('text',{x:4,y:12,class:'swing-axis-title'},short(yTitle,Math.floor(width/7))));
    return{x,y,width,height,left,right,bottom};
  }
  function emptyChart(svg,message){svg.onclick=null;svg.replaceChildren();const width=Math.max(300,svg.parentElement.clientWidth);svg.setAttribute('viewBox',`0 0 ${width} 300`);svg.append(svgNode('text',{x:width/2,y:145,'text-anchor':'middle'},message));}
  function drawScatter(){
    $('chart-tooltip').hidden=true;
    const svg=$('scatter-chart'),xKey=$('chart-x').value,yKey=$('chart-y').value,xMetric=metricMap.get(xKey),yMetric=metricMap.get(yKey);
    if(!xMetric||!yMetric){emptyChart(svg,'Ingen målefelt tilgjengelig');$('scatter-note').textContent='';return;}
    const rows=paired(physical,xKey,yKey);
    if(!rows.length){emptyChart(svg,'Ingen slag har begge målingene i utvalget');$('scatter-note').textContent='Velg andre felt eller utvid filtrene.';return;}
    const points=rows.map(row=>({row,x:convert(row.values[xKey],xMetric,units),y:convert(row.values[yKey],yMetric,units)}));
    const base=chartBase(svg,metricExtent(points.map(p=>p.x),xMetric,/Side|Offset|Path|Angle/.test(xKey)),metricExtent(points.map(p=>p.y),yMetric),metricLabel(xMetric),metricLabel(yMetric),xMetric,yMetric);
    const clubs=unique(points.map(p=>p.row.club)).sort(compareClubs),tooltip=$('chart-tooltip'),wrap=$('scatter-wrap');
    for(const point of points){const circle=svgNode('circle',{cx:base.x(point.x),cy:base.y(point.y),r:points.length>800?3:4,fill:palette[clubs.indexOf(point.row.club)%palette.length],class:'swing-point'});
      const label=`${clubLabel(point.row.club)} · hull ${point.row.hole??'—'}, slag ${point.row.number??'—'}\n${roundLabel(roundMap.get(point.row.round_id))}\n${xMetric.label}: ${format(point.x,xMetric)} ${unitLabel(xMetric,units)}\n${yMetric.label}: ${format(point.y,yMetric)} ${unitLabel(yMetric,units)}`;
      circle.append(svgNode('title',{},label));circle.addEventListener('click',event=>{event.stopPropagation();tooltip.hidden=true;openShot(point.row);});
      circle.addEventListener('pointerenter',()=>{tooltip.textContent=label;tooltip.hidden=false;});circle.addEventListener('pointerleave',()=>{tooltip.hidden=true;});
      circle.addEventListener('pointermove',event=>{const rect=wrap.getBoundingClientRect();tooltip.style.left=Math.max(0,Math.min(rect.width-tooltip.offsetWidth,event.clientX-rect.left+12))+'px';tooltip.style.top=Math.max(0,event.clientY-rect.top-tooltip.offsetHeight-10)+'px';});
      svg.append(circle);
    }
    svg.onclick=event=>{const rect=svg.getBoundingClientRect(),px=(event.clientX-rect.left)*base.width/rect.width,py=(event.clientY-rect.top)*base.height/rect.height;let nearest=null,distance=17;for(const p of points){const d=Math.hypot(base.x(p.x)-px,base.y(p.y)-py);if(d<distance){nearest=p;distance=d;}}if(nearest)openShot(nearest.row);};
    const r=correlation(physical,xKey,yKey);$('scatter-note').textContent=`${rows.length} av ${physical.length} slag har begge verdier.${r==null?'':` Korrelasjon r = ${format(r,null,2)}.`} Farge viser kølle.`;
  }
  function drawTrend(){
    const svg=$('trend-chart'),key=$('primary-metric').value,metric=metricMap.get(key);
    if(!metric){emptyChart(svg,'Ingen målefelt tilgjengelig');return;}
    const groups=[...grouped(physical,row=>row.round_id)].map(([id,rows])=>({round:roundMap.get(id),stat:summary(valuesFor(rows,key))})).filter(g=>g.stat.n).sort((a,b)=>(a.round.date??'').localeCompare(b.round.date??'')||a.round.id-b.round.id);
    if(!groups.length){emptyChart(svg,'Ingen verdier i dette utvalget');$('trend-note').textContent='Utvid filtrene eller velg et annet målefelt.';return;}
    const bounds=metricExtent(groups.flatMap(g=>[g.stat.mean-g.stat.sd,g.stat.mean+g.stat.sd]),metric);
    const base=chartBase(svg,groups.length===1?[-1,1]:[-.3,groups.length-.7],bounds,'Runder · trykk for å avgrense',metricLabel(metric),null,metric);
    let path='';groups.forEach((group,i)=>{const x=base.x(i),y=base.y(group.stat.mean);path+=(i?' L ':'M ')+x+' '+y;svg.append(svgNode('line',{x1:x,x2:x,y1:base.y(metric.derived?Math.max(0,group.stat.mean-group.stat.sd):group.stat.mean-group.stat.sd),y2:base.y(group.stat.mean+group.stat.sd),class:'swing-range'}));});
    svg.append(svgNode('path',{d:path,class:'swing-trend'}));
    groups.forEach((group,i)=>{const circle=svgNode('circle',{cx:base.x(i),cy:base.y(group.stat.mean),r:5,fill:'#244666',class:'swing-point'});circle.append(svgNode('title',{},`${roundLabel(group.round)}\nSnitt ${format(group.stat.mean,metric)} ${unitLabel(metric,units)} · n=${group.stat.n}`));circle.addEventListener('click',()=>selectRound(group.round.id));svg.append(circle);
      const stride=Math.max(1,Math.ceil(groups.length/4));if(i%stride===0||i===groups.length-1)svg.append(svgNode('text',{x:base.x(i),y:base.height-base.bottom+22,'text-anchor':'middle'},dateLabel(group.round).replace(/\s\d{4}$/,'')));
    });
    $('trend-note').textContent=`${groups.length} runder med verdi i det valgte utvalget. Hvert punkt beregnes fra slagene i den runden.`;
  }
  function selectRound(id){$('filter-round').value=String(id);page=0;update();$('filter-round').focus();}
  function drawComparison(){
    const body=$('comparison-table').tBodies[0];body.replaceChildren();const key=$('primary-metric').value,metric=metricMap.get(key);if(!metric)return;
    const byRound=$('group-by').value==='round';let groups=[...grouped(physical,row=>byRound?row.round_id:row.club)];
    groups.sort((a,b)=>byRound?(roundMap.get(b[0]).date??'').localeCompare(roundMap.get(a[0]).date??''):compareClubs(a[0],b[0]));
    for(const [id,rows]of groups){const stat=summary(valuesFor(rows,key)),tr=el('tr'),td=el('td');td.append(button(byRound?roundLabel(roundMap.get(id)):clubLabel(id),()=>{if(byRound)selectRound(id);else{$('filter-club').value=id;if(id==='Putter')$('filter-kind').value='putter';page=0;update();$('filter-club').focus();}}));tr.append(td);
      for(const text of [stat.n,format(stat.mean,metric),format(stat.median,metric),format(stat.sd,metric),stat.n?`${format(stat.min,metric)} – ${format(stat.max,metric)}`:'—'])tr.append(el('td',String(text),'swing-number'));body.append(tr);}
    if(!groups.length){const cell=el('td','Ingen fysiske slag i dette utvalget.');cell.colSpan=6;body.append(el('tr'));body.lastChild.append(cell);}
  }
  function drawColumnPicker(){
    const container=$('column-options');container.replaceChildren();
    for(const metric of data.metrics){const label=el('label'),input=el('input');input.type='checkbox';input.checked=selectedColumns.includes(metric.key);input.value=metric.key;input.addEventListener('change',()=>{if(input.checked)selectedColumns.push(metric.key);else selectedColumns=selectedColumns.filter(k=>k!==metric.key);drawShots();saveUrl();});label.append(input,document.createTextNode(metricLabel(metric)));container.append(label);}
  }
  function drawShots(){
    const table=$('shot-table');table.tHead.replaceChildren();table.tBodies[0].replaceChildren();const head=el('tr');
    for(const name of ['Slag / runde','Hull nr.','Par','Kølle','Hendelse'])head.append(el('th',name));
    for(const key of selectedColumns){const metric=metricMap.get(key),th=el('th');th.scope='col';th.setAttribute('aria-sort',sortKey===key?(sortDirection==='asc'?'ascending':'descending'):'none');th.title=metric.label+' — '+metric.description;th.append(button(metricLabel(metric,true)+(sortKey===key?(sortDirection==='asc'?' ↑':' ↓'):''),()=>{if(sortKey===key)sortDirection=sortDirection==='asc'?'desc':'asc';else{sortKey=key;sortDirection='desc';}page=0;drawShots();}));head.append(th);}
    table.tHead.append(head);const rows=sortKey?sortRows(filtered,sortKey,sortDirection):filtered;
    const pages=Math.max(1,Math.ceil(rows.length/25));page=Math.max(0,Math.min(page,pages-1));
    for(const row of rows.slice(page*25,page*25+25)){const tr=el('tr'),first=el('td'),round=roundMap.get(row.round_id);first.append(button(`Slag ${row.number??'—'}${row.phase==='playoff'?' · Omspill':''}`,()=>openShot(row)),el('small',roundLabel(round)));tr.append(first,el('td',row.hole??'—'),el('td',row.par??'—'),el('td',clubLabel(row.club)));
      const event=el('td');event.append(el('span',row.event_label,row.eligible?'':'swing-event-badge'));tr.append(event);
      for(const key of selectedColumns){const metric=metricMap.get(key);tr.append(el('td',format(convert(row.values[key],metric,units),metric),'swing-number'));}
      table.tBodies[0].append(tr);
    }
    if(!rows.length){const td=el('td','Ingen registrerte slag eller hendelser passer filtrene.');td.colSpan=5+selectedColumns.length;const tr=el('tr');tr.append(td);table.tBodies[0].append(tr);}
    $('page-prev').disabled=page===0;$('page-next').disabled=page>=pages-1;
    $('page-label').textContent=rows.length?`${page*25+1}–${Math.min((page+1)*25,rows.length)} av ${rows.length}`:'0 treff';
  }
  function drawDictionary(){
    const container=$('field-directory');container.replaceChildren();const search=$('field-search').value.trim().toLocaleLowerCase('nb');let shown=0;
    for(const metric of data.metrics){if(search&&!`${metric.label} ${metric.key} ${metric.group} ${metric.description} ${unitLabel(metric,units)} ${metric.raw_unit}`.toLocaleLowerCase('nb').includes(search))continue;
      const n=physical.filter(row=>isNumber(row.values[metric.key])).length,all=filtered.filter(row=>isNumber(row.values[metric.key])).length;
      const card=el('article',null,'swing-field-card');card.append(el('h4',metricLabel(metric)),el('code',metric.key),el('p',metric.description),el('p',`${n} av ${physical.length} fysiske slag med verdi${filtered.length!==physical.length?` · ${all} hendelser med verdi`:''}. Original enhet: ${metric.raw_unit||'forholdstall'}.`));
      const footer=el('footer');footer.append(button('Utforsk dette feltet',()=>{$('primary-metric').value=metric.key;update();$('primary-metric').scrollIntoView({block:'center',behavior:'smooth'});}));
      if(metric.source){const link=el('a','Definisjon ↗');link.href=metric.source;link.target='_blank';link.rel='noopener noreferrer';footer.append(link);}card.append(footer);container.append(card);shown++;
    }
    for(const field of data.context_fields){if(!search&&!$('show-context').checked)continue;if(search&&!`${field.key} ${field.label} ${field.description}`.toLowerCase().includes(search))continue;const n=filtered.filter(row=>Object.hasOwn(row.context,field.key)).length;
      const card=el('article',null,'swing-field-card');card.append(el('h4',field.label),el('code',field.key),el('p',field.description),el('p',`${n} registrerte hendelser med verdi i utvalget. Åpne enkeltslaget for originalverdi.`));container.append(card);shown++;}
    $('field-count').textContent=`${data.metrics.length} målefelt + ${data.context_fields.length} kontekstfelt`;
    if(!shown)container.append(el('p','Ingen felt passer søket.'));
  }
  function readable(value){if(value&&typeof value==='object'&&value.open_detail)return `${value.items} verdier · se originalfelt`;return typeof value==='object'?JSON.stringify(value):String(value);}
  async function openLinkedShot(){
    const params=new URL(location.href).searchParams,key=params.get('shot');
    if(!key)return;
    const roundId=params.get('round_id'),round=roundMap.get(Number(roundId));
    if(!round || !/^[0-9a-f]{24}$/.test(key)){$('swing-status').hidden=false;$('swing-status').textContent='Lenken til slaget er ugyldig. Åpne den komplette slaglisten for runden.';return;}
    let row=data.events.find(event=>event.round_id===round.id&&event.key===key);
    try{
      if(!row){
        // The complete list also exposes repeated archive references omitted
        // from statistical samples. Resolve those through the owner-scoped GET.
        const response=await fetch(root.dataset.detailBase+round.id+'/'+key,{credentials:'same-origin',cache:'no-store'});
        if(!response.ok||response.redirected)throw new Error('shot');
        const detail=await response.json();row=detail.event;
        for(const metric of detail.metrics)metricMap.set(metric.key,metric);
        for(const field of detail.context_fields)contextMap.set(field.key,field);
      }
      await openShot(row);
    }catch{$('swing-status').hidden=false;$('swing-status').textContent='Slaget finnes ikke lenger i denne importen. Åpne slaglisten på nytt.';}
  }
  async function openShot(row){
    const dialog=$('shot-dialog'),sequence=++detailSequence,round=roundMap.get(row.round_id);
    shotMap.reset();$('detail-map-status').textContent='Leser registrerte posisjoner …';
    $('detail-eyebrow').textContent=roundLabel(round)+(row.par!=null?` · par ${row.par}`:'');$('detail-title').textContent=`${clubLabel(row.club)} · hull ${row.hole??'—'} · slag ${row.number??'—'}`;
    const content=$('detail-content');content.replaceChildren();
    if(!row.eligible)content.append(el('p',`${row.event_label}: Dette er en registrert hendelse og brukes ikke som en fysisk sving i diagrammer eller snitt.`,'swing-warning'));
    const groups=grouped(Object.entries(row.values).map(([key,value])=>({metric:metricMap.get(key),value})),item=>item.metric.group);
    for(const [group,items]of groups){const section=el('section',null,'swing-detail-group'),grid=el('div',null,'swing-detail-grid');section.append(el('h4',group));
      for(const {metric,value}of items){const item=el('div',null,'swing-detail-item'),label=el('span',metric.label);label.title=metric.description;label.append(el('small',metric.key));item.append(label,el('strong',`${format(convert(value,metric,units),metric)} ${unitLabel(metric,units)}`));grid.append(item);}section.append(grid);content.append(section);}
    const context=el('details'),contextGrid=el('div',null,'swing-detail-grid');context.append(el('summary','Slagkontekst, tider og posisjoner'));
    for(const [key,value]of Object.entries(row.context)){const item=el('div',null,'swing-detail-item');const label=el('span',contextMap.get(key)?.label??key);label.title=contextMap.get(key)?.description??'';label.append(el('small',key));item.append(label,el('strong',readable(value)));contextGrid.append(item);}context.append(contextGrid);content.append(context);
    $('detail-raw').textContent='';$('detail-raw-status').textContent='Leser originalfeltene …';$('detail-archive').href=root.dataset.archiveBase+round.archive_id;
    if(!dialog.open)dialog.showModal();
    try{
      const response=await fetch(root.dataset.detailBase+row.round_id+'/'+row.key,{credentials:'same-origin',cache:'no-store'});
      if(!response.ok||response.redirected)throw new Error('detail');const detail=await response.json();
      if(sequence!==detailSequence)return;
      shotMap.show(detail.geometry,data.field_language);
      $('detail-raw').textContent=JSON.stringify(detail.raw,null,2);$('detail-raw-status').textContent='Originalverdier beholdes. Hastighet er m/s her; visningen over bruker valgt enhet.';
    }catch{if(sequence===detailSequence){$('detail-map-status').textContent='Kunne ikke hente slagets posisjoner.';$('detail-raw-status').textContent='Kunne ikke lese originalfeltene. Slaget kan være oppdatert av en nyere synk; last siden på nytt.';}}
  }
  async function saveLanguage(){
    const select=$('field-language'),old=savedLanguage;select.disabled=true;$('language-status').textContent='Lagrer …';
    try{
      const response=await fetch(root.dataset.preferencesUrl,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.trackmanCsrf,'X-Shanklife-CSRF':document.querySelector('meta[name="shanklife-csrf-token"]')?.content??''},body:JSON.stringify({field_language:select.value})});
      if(!response.ok||response.redirected||!response.headers.get('Content-Type')?.includes('application/json'))throw new Error('preference');
      const result=await response.json();if(!['en','nb'].includes(result.field_language))throw new Error('preference');
      savedLanguage=result.field_language;saveUrl();await load();$('language-status').textContent='Lagret på din bruker.';
    }catch{select.value=old;$('language-status').textContent='Kunne ikke lagre. Prøv igjen.';}
    finally{select.disabled=false;}
  }
  function drawApproaches(){
    const rows=filtered.filter(row=>row.regulation_approach),key='derived.regulationProximity',metric=metricMap.get(key),values=rows.map(r=>r.values[key]).filter(isNumber),stat=summary(values.map(v=>convert(v,{unit:'distance'},units))),known=rows.filter(r=>typeof r.approach_green==='boolean');
    const container=$('approach-stats');container.replaceChildren();
    const english=data.field_language==='en',unit=units.distance==='yd'?'yd':'m';
    const cards=[[english?'Approaches':'Innspill',String(rows.length)],[english?'Mean Proximity':'Snittavstand',stat.n?format(stat.mean,{unit:'distance'})+' '+unit:'—'],[english?'Median Proximity':'Medianavstand',stat.n?format(stat.median,{unit:'distance'})+' '+unit:'—'],[english?'Green Hit':'Treff på green',known.length?format(100*known.filter(r=>r.approach_green).length/known.length,null,0)+' %':'—']];
    for(const [label,value]of cards){const card=el('div',null,'swing-approach-stat');card.append(el('span',label),el('strong',value));container.append(card);}
    const thresholds=[3,5,10].map(m=>`Innen ${format(convert(m,{unit:'distance'},units),{unit:'distance'})} ${unit}: ${values.filter(v=>v<=m).length}/${values.length}`);
    $('approach-note').textContent=rows.length?`Avstand registrert for ${values.length} av ${rows.length} innspill. ${thresholds.join(' · ')}. Treff på green bruker ${known.length} innspill med kjent sluttleie. Slag som starter på greenen er utelatt. Avstanden er horisontal og beregnet fra posisjonene.`:'Ingen reguleringsinnspill i dette utvalget. Utvid filtrene for å se innspillene.';
    $('explore-approach').disabled=!metricMap.has(key);
  }
  function exportCsv(){
    const columns=data.metrics,contextKeys=data.context_fields.map(f=>f.key);
    const english=data.field_language==='en';
    const headers=[...(english?['Round','Date','Course','Hole','Par','Shot','Club','Event','Physical Swing']:['Runde','Dato','Bane','Hull nr.','Par','Slag','Kølle','Hendelse','Brukt som fysisk slag']),...columns.map(m=>`${metricLabel(m)} [${m.key}]`),...contextKeys.map(k=>(english?'Context: ':'Kontekst: ')+k)];
    const lines=[headers.map(csvCell).join(';')];
    for(const row of filtered){const round=roundMap.get(row.round_id);const values=[round.id,round.date??'',round.course,row.hole,row.par,row.number,clubLabel(row.club),row.event_label,row.eligible?(english?'Yes':'Ja'):(english?'No':'Nei'),...columns.map(metric=>convert(row.values[metric.key],metric,units)),...contextKeys.map(k=>row.context[k])];lines.push(values.map(csvCell).join(';'));}
    const blob=new Blob(['\uFEFF'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'}),link=el('a');link.href=URL.createObjectURL(blob);link.download='trackman-svingdata.csv';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
}
