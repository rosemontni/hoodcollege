const data=JSON.parse(document.getElementById('evidence').textContent);
const monthID=s=>Number(s.slice(0,4))*12+Number(s.slice(5,7))-1;
const monthName=m=>new Date(Math.floor(m/12),m%12,1).toLocaleString('en-US',{month:'short',year:'numeric'});
const rows=data.rows.filter(a=>a.published && a.published<=data.date);
const end=monthID(data.date), start=Math.min(end,...rows.map(a=>monthID(a.published)));
const roles=new Map();
for(const a of rows){
  a.m=monthID(a.published);
  a.names=Object.keys(a.people||{}).sort();
  a.names.forEach(n=>roles.set(n,a.people[n]));
  a.sports=a.source_id.startsWith('hood_athletics');
}
function snapshot(month,span,source,minimum){
  const stories=[], ties=new Map(), adj=new Map();
  for(const a of rows){
    if(a.m>month || (span && a.m<=month-span) || (source!='all' && a.sports!=(source=='sports'))) continue;
    stories.push(a);
    a.names.forEach((n,i)=>{
      if(!adj.has(n)) adj.set(n,new Set());
      for(let j=0;j<i;j++){
        const b=a.names[j],key=JSON.stringify([n,b]);
        if(!ties.has(key)) ties.set(key,{n,b,count:0});
        ties.get(key).count++;
      }
    });
  }
  for(const [key,{n,b,count}] of ties){
    if(count<minimum){ties.delete(key);continue;}
    adj.get(n).add(b);adj.get(b).add(n);
  }
  return {stories,ties,adj,...measure(adj)};
}
// DFS low links give the pieces left behind by removing any one vertex.
function measure(adj){
  const seen=new Map(),low=new Map(),pieces=new Map(),loss=new Map();
  let largest=0,groups=0;
  function visit(n,parent,component){
    seen.set(n,seen.size);low.set(n,seen.get(n));component.push(n);
    let size=1;
    const splits=[];
    for(const b of adj.get(n)){
      if(b===parent) continue;
      if(seen.has(b)) low.set(n,Math.min(low.get(n),seen.get(b)));
      else{
        const count=visit(b,n,component);
        size+=count;
        low.set(n,Math.min(low.get(n),low.get(b)));
        if(low.get(b)>=seen.get(n)) splits.push(count);
      }
    }
    pieces.set(n,splits);
    return size;
  }
  for(const n of adj.keys()){
    if(seen.has(n))continue;
    const members=[],size=visit(n,null,members);
    largest=Math.max(size,largest);groups++;
    for(const v of members){
      let remaining=size-1,total=0;
      for(const part of pieces.get(v)){remaining-=part;total+=part*remaining;}
      loss.set(v,total);
    }
  }
  return {largest,groups,loss};
}
function rng(seed){
  return ()=>((seed=seed*16807%2147483647)/2147483647);
}
function experiment(frame,strategy,seed){
  const adj=new Map([...frame.adj].map(([n,set])=>[n,new Set(set)]));
  const random=rng(seed),steps=[{largest:frame.largest,groups:frame.groups}];
  let state=frame;
  while(adj.size && steps.length<=30){
    const names=[...adj.keys()].sort();
    if(strategy!==2) names.sort((a,b)=>(strategy===0 && state.loss.get(b)-state.loss.get(a)) || adj.get(b).size-adj.get(a).size);
    const n=names[strategy===2?Math.floor(random()*names.length):0];
    for(const b of adj.get(n))adj.get(b).delete(n);
    adj.delete(n);
    const lost=state.loss.get(n);
    state=measure(adj);
    steps.push({n,lost,largest:state.largest,groups:state.groups});
  }
  return steps;
}
const get=id=>document.getElementById(id);
function add(parent,tag,text,cls){
  const el=document.createElement(tag);
  el.textContent=text;if(cls)el.className=cls;
  parent.append(el);return el;
}
const canvas=get('field'),ctx=canvas.getContext('2d');
const pos=new Map(),random=rng(51);
function layout(){
  const {adj,ties}=snapshot(end,0,'all',1);
  for(const [n,links] of adj){
    pos.set(n,{x:random()*800,y:random()*500,dx:0,dy:0,links});
  }
  const points=[...pos.values()],links=[...ties.values()].map(e=>[pos.get(e.n),pos.get(e.b)]);
  for(let k=0;k<145;k++){
    const cool=1-k/150;
    for(let i=0;i<points.length;i++){
      const a=points[i];
      for(let j=0;j<i;j++){
        const b=points[j],x=a.x-b.x,y=a.y-b.y,d=x*x+y*y+1;
        if(d>18000)continue;
        const f=52/d;
        a.dx+=x*f;a.dy+=y*f;b.dx-=x*f;b.dy-=y*f;
      }
    }
    for(const [a,b] of links){
      const x=a.x-b.x,y=a.y-b.y,f=.065*(1-24/(Math.hypot(x,y)+1));
      a.dx-=x*f;a.dy-=y*f;b.dx+=x*f;b.dy+=y*f;
    }
    for(const p of points){
      p.x=Math.max(8,Math.min(792,p.x+cool*12*Math.tanh((p.dx+(400-p.x)*.012)/12)));
      p.y=Math.max(8,Math.min(492,p.y+cool*12*Math.tanh((p.dy+(250-p.y)*.014)/12)));
      p.dx=p.dy=0;
    }
  }
}
let frame,prior,focusName,series,seed=42,excluded=new Set(),timer,curveTimer,historyData;
const time=get('time'),step=get('step'),strategy=get('strategy'),person=get('person');
function fragments(){
  const groups=new Map(),sizes=[];
  if(!excluded.size)return {groups,sizes};
  for(const n of frame.adj.keys()){
    if(groups.has(n)||excluded.has(n))continue;
    const id=sizes.length,queue=[n];groups.set(n,id);
    for(const v of queue)for(const b of frame.adj.get(v)){
      if(!groups.has(b)&&!excluded.has(b)){groups.set(b,id);queue.push(b);}
    }
    sizes.push(queue.length);
  }
  return {groups,sizes};
}
function draw(){
  const {groups,sizes}=fragments();
  const color=n=>'hsl('+((groups.get(n)*137)%360)+' 83% 70%)';
  const info=get('fracture');
  info.hidden=!excluded.size;
  get('legendLab').hidden=excluded.size>0;
  info.textContent=excluded.size+' removed · '+sizes.length+' groups · largest '+Math.max(0,...sizes)+' people. Colors now show separate groups. Crosses mark removals.';
  const w=canvas.clientWidth,h=canvas.clientHeight,r=Math.min(devicePixelRatio,2);
  canvas.width=w*r;canvas.height=h*r;ctx.scale(r,r);
  for(const p of pos.values()){p.u=10+p.x*(w-20)/800;p.v=10+p.y*(h-20)/500;}
  function line(e,old){
    const a=pos.get(e.n),b=pos.get(e.b);
    const cut=excluded.has(e.n)||excluded.has(e.b);
    const active=e.n===focusName||e.b===focusName;
    ctx.strokeStyle=cut?'#ff705c':old?'#ff937790':active?'#ffe194':prior.ties.has(e.key)?'#7293af85':'#50e5ce';
    if(excluded.size&&!cut)ctx.strokeStyle=color(e.n);
    ctx.setLineDash(cut||old?[3,4]:[]);
    ctx.lineWidth=active?2.1:Math.min(3,.7+e.count*.3);
    ctx.beginPath();ctx.moveTo(a.u,a.v);ctx.lineTo(b.u,b.v);ctx.stroke();
  }
  for(const [key,e] of prior.ties)if(!excluded.size&&!frame.ties.has(key))line(e,true);
  for(const [key,e] of frame.ties)line({...e,key},false);
  ctx.setLineDash([]);
  for(const [n,links] of frame.adj){
    const {u,v}=pos.get(n),size=2.8+Math.sqrt(links.size)*1.35;
    ctx.fillStyle=excluded.has(n)?'#0b2130':excluded.size?color(n):data.colors[roles.get(n)]||'#687784';
    ctx.strokeStyle=excluded.has(n)?'#ff725d':n===focusName?'#ffe194':'#cce9ff';ctx.lineWidth=n===focusName?3:.8;
    ctx.beginPath();ctx.arc(u,v,size,0,7);ctx.fill();ctx.stroke();
    if(excluded.has(n)){
      ctx.strokeStyle='#ff725d';ctx.lineWidth=3;
      ctx.beginPath();ctx.moveTo(u-7,v-7);ctx.lineTo(u+7,v+7);ctx.moveTo(u+7,v-7);ctx.lineTo(u-7,v+7);ctx.stroke();
    }
  }
}
function nearest(e){
  let name=null,best=15;
  for(const n of frame.adj.keys()){
    const {u,v}=pos.get(n),d=Math.hypot(e.offsetX-u,e.offsetY-v);
    if(d<best){name=n;best=d;}
  }
  return name;
}
canvas.onpointermove=e=>{
  const n=nearest(e),tip=get('tip');
  tip.hidden=!n;if(!n)return;
  tip.textContent=n+' · '+frame.adj.get(n).size+' neighbors';
  tip.style.left=Math.min(canvas.clientWidth-185,e.offsetX+10)+'px';
  tip.style.top=canvas.offsetTop+e.offsetY-40+'px';
};
canvas.onpointerleave=()=>get('tip').hidden=true;
canvas.onclick=e=>{const n=nearest(e);if(n){stop();inspect(n);}};
function inspect(n){
  focusName=n;person.value=n||'';
  const box=get('bio'),list=get('papers');box.replaceChildren();list.replaceChildren();
  if(n){
    add(box,'b',roleLabel(roles.get(n))+' · '+frame.adj.get(n).size+' neighbors');
    add(box,'p','Removing '+n+' disconnects '+frame.loss.get(n).toLocaleString()+' pairs of other people.');
  }
  const articles=frame.stories.filter(a=>!n||a.names.includes(n));
  add(list,'b',articles.length+' stories in this window');
  for(const a of articles){
    add(list,'small',a.published+' · '+a.names.length+' named');
    add(list,'a',a.title).href=a.url;
    if(n) for(const other of a.names.filter(b=>b!==n)){
      add(list,'button',other).onclick=()=>inspect(other);
    }
  }
  draw();
}
function roleLabel(r){return r==='person'?'Unclassified':r[0].toUpperCase()+r.slice(1);}
person.onchange=()=>{stop();inspect(person.value);};
const current=m=>snapshot(m,+get('span').value,get('sources').value,+get('threshold').value);
function explainChanges(){
  const box=get('drivers');box.replaceChildren();
  for(const [label,from,to] of [['Entered',frame,prior],['Left',prior,frame]]){
    const other=new Set(to.stories);
    let top=null,count=0;
    for(const a of from.stories){
      if(other.has(a))continue;
      let delta=0;
      a.names.forEach((n,i)=>{
        for(let j=0;j<i;j++){
          const key=JSON.stringify([n,a.names[j]]);
          if(from.ties.has(key)&&!to.ties.has(key))delta++;
        }
      });
      if(delta>count){count=delta;top=a;}
    }
    if(top){
      add(box,'small',label+' · '+count+' changed links · '+top.published);
      add(box,'a',top.title).href=top.url;
    }
  }
}
function update(){
  restore();
  const m=+time.value;
  frame=current(m);prior=current(m-1);
  get('month').textContent=monthName(m);
  get('prev').disabled=m===start;get('next').disabled=m===end;
  for(const b of get('history').children)b.setAttribute('aria-pressed',+b.value===m);
  const stats=get('stats');stats.replaceChildren();
  for(const [k,v] of Object.entries({'Stories':frame.stories.length,'People':frame.adj.size,'Links':frame.ties.size,'Largest group':frame.largest})){
    const box=add(stats,'div','');add(box,'strong',v);add(box,'span',k);
  }
  const delta=frame.largest-prior.largest;
  get('change').textContent=delta?'Largest group '+(delta>0?'grew by ':'shrank by ')+Math.abs(delta):'Largest group unchanged';
  const fresh=[...frame.ties.keys()].filter(k=>!prior.ties.has(k)).length;
  get('why').textContent=monthName(Math.max(start,+get('span').value?m-get('span').value+1:start))+' – '+monthName(m)+' · '+fresh+' links entered, '+(prior.ties.size+fresh-frame.ties.size)+' left since last month.';
  explainChanges();
  person.replaceChildren(new Option('Browse all stories',''));
  const names=[...frame.adj.keys()].sort();
  names.forEach(n=>person.add(new Option(n,n)));
  const top=names.sort((a,b)=>frame.loss.get(b)-frame.loss.get(a)||frame.adj.get(b).size-frame.adj.get(a).size)[0];
  inspect(top);
  simulate();
}
function historyChart(){
  stop();
  const bars=get('history');bars.replaceChildren();
  historyData=[];
  for(let i=start;i<=end;i++)historyData.push(current(i).largest);
  const high=Math.max(1,...historyData);
  historyData.forEach((v,i)=>{
    const b=add(bars,'button','');b.value=start+i;
    b.title=monthName(start+i)+' · '+v+' people';b.setAttribute('aria-label',b.title);
    b.style.height=Math.max(3,v/high*100)+'%';b.onclick=()=>seek(start+i);
  });
  const jumps=get('jumps');jumps.replaceChildren();
  const diffs=historyData.map((v,i)=>i?v-historyData[i-1]:0);
  for(const d of [Math.max(...diffs),Math.min(...diffs)]){
    if(!d)continue;
    const m=start+diffs.indexOf(d);
    add(jumps,'button',(d>0?'Biggest gain  +':'Biggest drop  ')+d+' · '+monthName(m)).onclick=()=>seek(m);
  }
  update();
}
function stop(){clearInterval(timer);timer=null;get('play').textContent='▶ Play';}
function seek(m){stop();time.value=m;update();}
time.min=start;time.max=end;time.value=end;
get('first').textContent=monthName(start);get('last').textContent=monthName(end);
time.oninput=()=>seek(time.value);
get('next').onclick=()=>seek(+time.value+1);get('prev').onclick=()=>seek(+time.value-1);
get('play').onclick=()=>{
  if(timer)return stop();
  if(+time.value===end)seek(Math.max(start,end-11));
  get('play').textContent='Ⅱ Pause';
  timer=setInterval(()=>{time.value++;update();if(+time.value===end)stop();},950);
};
for(const id of ['span','threshold','sources'])get(id).onchange=historyChart;
function restore(){
  clearInterval(curveTimer);curveTimer=null;step.value=0;excluded.clear();
  get('crack').textContent='▶ Run experiment';
}
function simulate(){
  series=[0,1,2].map(s=>experiment(frame,s,seed));
  step.max=series[0].length-1;
  get('limit').textContent=step.max+' removed';
  get('crack').disabled=!+step.max;
  showStep();
}
function showStep(){
  const route=series[strategy.value],i=+step.value,now=route[i];
  const removed=route.slice(1,i+1).map(x=>x.n);
  excluded=new Set(removed);
  const pct=v=>100*v/Math.max(1,frame.largest);
  const x=j=>40+450*j/Math.max(1,+step.max);
  const y=v=>180-1.6*pct(v);
  const colors=['#bd4165','#00766e','#4365c7'];
  let svg='<svg class="chart" viewBox="0 0 510 210" role="img" aria-label="Largest group remaining after successive removals">';
  for(let j=0;j<=4;j++)svg+='<path d="M40 '+(20+j*40)+'h450" stroke="#dce5e9"/><text x="0" y="'+(24+j*40)+'">'+(100-25*j)+'%</text>';
  for(const k of [2,1,0]){
    svg+='<polyline fill="none" stroke="'+colors[k]+'" stroke-width="'+(+strategy.value===k?4:2)+'" points="'+series[k].map((v,j)=>x(j)+','+y(v.largest)).join(' ')+'"/>';
  }
  svg+='<path d="M'+x(i)+' 10V190" stroke="#172f47" stroke-dasharray="4 4"/><circle cx="'+x(i)+'" cy="'+y(now.largest)+'" r="6" fill="'+colors[strategy.value]+'"/></svg>';
  const chart=get('curve');chart.innerHTML=svg;
  ['Bridges','Hubs','Random · seed '+seed].forEach((label,k)=>{
    const b=add(chart,'button',label+'  '+Math.round(pct(series[k][i].largest))+'%');
    b.style.color=colors[k];b.onclick=()=>{strategy.value=k;showStep();};
  });
  get('removed').textContent=i+' removed';
  get('impact').textContent=frame.largest?'Largest group  '+frame.largest+' → '+now.largest:'No people in this window';
  const half=route.findIndex(v=>v.largest<=frame.largest/2);
  get('half').disabled=half<0||!frame.largest;
  get('half').onclick=()=>{step.value=half;step.oninput();get('stats').scrollIntoView();};
  get('outcome').textContent=frame.largest?
    (half<0?'The group stays above half size throughout this run.':'The largest group first falls to half size or less after '+half+' removals.')+
    (now.n?' Last removal disconnected '+now.lost+' other pairs.':''):'Try another month or source.';
  const victims=get('victims');victims.replaceChildren();
  for(const n of removed)add(victims,'button',n).onclick=()=>{inspect(n);get('stats').scrollIntoView();};
  draw();
}
step.oninput=()=>{stop();clearInterval(curveTimer);curveTimer=null;get('crack').textContent='▶ Run experiment';showStep();};
strategy.onchange=step.oninput;
get('reset').onclick=()=>{stop();restore();showStep();};
get('shuffle').onclick=()=>{stop();seed++;simulate();};
get('crack').onclick=()=>{
  stop();
  if(curveTimer)return step.oninput();
  if(step.value===step.max)restore();
  get('crack').textContent='Ⅱ Pause';
  if(innerWidth>920)get('field').scrollIntoView({block:'start'});
  curveTimer=setInterval(()=>{step.value++;showStep();if(step.value===step.max)step.oninput();},500);
};
get('limits').textContent=rows.length+' dated articles through '+data.date+'. '+data.rows.filter(a=>!a.published).length+' undated articles excluded. Isolated people count as groups of one.';
for(const r of new Set(roles.values())){
  const dot=add(get('legendLab'),'span',roleLabel(r));dot.style.setProperty('--c',data.colors[r]);
}
layout();historyChart();
new ResizeObserver(draw).observe(canvas);

function seasons(){
  const grid=get('heat');
  add(grid,'span','Topic');
  for(let m=0;m<12;m++)add(grid,'b',monthName(m+24000).slice(0,3));
  const topics=[
    ['Commencement',/commencement/i],['Music',/concert|ensemble|choral|choir/i],
    ['Lectures',/lecture|symposium|keynote/i],['Exhibitions',/exhibit|gallery/i],
    ['Homecoming',/homecoming|reunion/i],['Scholarships',/scholarship/i],
    ['Athletics',/basketball|volleyball|soccer|lacrosse|swimming|track and field/i]
  ];
  let best=null,peak=0;
  for(const [topic,pattern] of topics){
    add(grid,'strong',topic);
    for(let m=0;m<12;m++){
      const matches=rows.filter(a=>a.m%12===m && pattern.test(a.title));
      const count=new Set(matches.map(a=>a.published.slice(0,4))).size;
      const b=add(grid,'button',count||'·');
      b.disabled=!count;
      const label=topic+' · '+monthName(m+24000).slice(0,3)+' · '+count+(count===1?' year':' years');
      b.title=label;b.setAttribute('aria-label',label);
      b.style.background='hsl(174 65% '+Math.max(26,97-count*10)+'%)';
      if(count>=4)b.style.color='white';
      b.onclick=()=>{
        const past=get('past');past.replaceChildren();add(past,'b',label);
        for(const a of matches)add(past,'a',a.published+' · '+a.title).href=a.url;
        for(const cell of grid.querySelectorAll('button'))cell.setAttribute('aria-pressed',cell===b);
      };
      if(count>peak){peak=count;best=b;}
    }
  }
  best?.click();
}
seasons();
