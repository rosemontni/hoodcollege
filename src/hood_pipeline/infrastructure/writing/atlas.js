const $ = selector => document.querySelector(selector);
let {nodes, edges, layouts, archive} = JSON.parse($('#model').textContent);
const map = $('#map'), plot = $('.plot'), graph = $('.graph');
const caption = $('.caption'), hint = caption.textContent;
let people = new Map(nodes.map(n => [n.id, n]));
const legend = $('#legend'), ranking = $('#ranking');
let selected = null, role = null, zoom = 1, drag = null;
const roles = new Map(archive ? Object.values(archive.people) : nodes.map(n => [n.role, n.color]));
const filters = new Map();

function element(parent, tag, content, className) {
  const el = document.createElement(tag);
  el.textContent = content;
  if (className) el.className = className;
  parent.append(el);
  return el;
}
function svg(parent, tag, attributes) {
  const el = document.createElementNS(map.namespaceURI, tag);
  for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
  parent.append(el);
  return el;
}
let noNames = false;
const activeRoles = new Set();
const sourceInputs = [];
const external = id => !id.startsWith('hood_') && !id.startsWith('reddit_') && id !== 'blue_grey';
const minimum = $('#degree'), limit = $('#limit');
if (archive) {
  $('.choices').hidden = false;
  const requested = new URLSearchParams(location.search).get('source');

  const single = Object.hasOwn(archive.sources, requested);
  const outside = requested === 'external';
  if (single || outside) minimum.value = 0;
  const total = Object.keys(archive.people).length;
  minimum.max = total;
  limit.max = Math.max(total, 25);
  for (const [id, label] of Object.entries(archive.sources).sort((a,b) => a[1].localeCompare(b[1]))) {
    const item = element($('#sourceList'), 'div', '');
    const row = element(item, 'label', '');
    const box = element(row, 'input', '');
    box.type = 'checkbox';
    box.value = id;
    box.checked = outside ? external(id) : !single || id === requested;
    box.onchange = refresh;
    const title = element(row, 'span', label);
    const stories = archive.articles.filter(([src]) => src === id);
    const names = new Set(stories.flatMap(([, ids]) => ids));
    const pairs = new Set();
    for (const [, ids] of stories) {
      for (const a of ids) for (const b of ids) if (a < b) pairs.add(JSON.stringify([a,b]));
    }
    const count = archive.counts[id];
    element(title, 'small', count + (count === 1 ? ' article' : ' articles') + ' · ' +
      names.size + (names.size === 1 ? ' person' : ' people') + ' · ' +
      pairs.size + (pairs.size === 1 ? ' link' : ' links'), 'sourceStats');
    sourceInputs.push(box);
    const only = element(item, 'button', 'Only');
    only.setAttribute('aria-label', 'Use only ' + label);
    only.onclick = () => {
      for (const input of sourceInputs) input.checked = input === box;
      $('#sources').open = false;
      refresh();
    };
  }
  for (const input of [minimum, limit]) {
    input.oninput = () => { if (input.value && input.validity.valid) refresh(); };
    input.onchange = () => {
      input.value = Math.max(+input.min, Math.min(+input.max, Math.floor(+input.value)));
      refresh();
    };
  }
  function checkAll(value) {
    for (const box of sourceInputs) box.checked = value;
    refresh();
  }
  $('#allSources').onclick = () => checkAll(true);
  $('#externalSources').onclick = () => {
    for (const box of sourceInputs) box.checked = external(box.value);
    minimum.value = 0;
    $('#sources').open = false;
    refresh();
  };
  $('#noSources').onclick = () => checkAll(false);
  $('#clearFilters').onclick = () => {
    activeRoles.clear();
    minimum.value = 1;
    limit.value = 25;
    $('#sources').open = false;
    checkAll(true);
  };
}

function refresh() {
  const sources = new Set(sourceInputs.filter(b => b.checked).map(b => b.value));
  $('#sources summary').textContent = sources.size === sourceInputs.length ? 'All sources' :
    sourceInputs.every(b => b.checked === external(b.value)) ? 'External sources' :
    sources.size === 1 ? archive.sources[[...sources][0]] : sources.size + ' sources';
  const links = new Map();
  const singleSource = sources.size === 1 ? [...sources][0] : null;
  for (const [source, names] of archive.articles) {
    if (!sources.has(source)) continue;
    const ids = names.filter(id => !activeRoles.size || activeRoles.has(archive.people[id][0]));
    for (const id of ids) {
      if (!links.has(id)) links.set(id, new Map());
      const contacts = links.get(id);
      for (const other of ids) {
        if (other !== id) contacts.set(other, (contacts.get(other) || 0) + 1);
      }
    }
  }
  const matches = Array.from(links.keys()).filter(id => links.get(id).size >= +minimum.value)
    .sort((a,b) => links.get(b).size - links.get(a).size || (a < b ? -1 : a > b ? 1 : 0));
  const ids = new Set(matches.slice(0, +limit.value));
  const top = links.get(matches[0])?.size || 1;
  const person = id => ({id, role:archive.people[id][0], color:archive.people[id][1]});
  edges = [];
  nodes = Array.from(ids, id => {
    const degree = links.get(id).size;
    const contacts = Array.from(links.get(id), ([other, weight]) => {
      if (ids.has(other) && id < other) edges.push({source:id, target:other, weight});
      return {...person(other), weight};
    }).sort((a,b) => b.weight - a.weight || a.id.localeCompare(b.id));
    return {...person(id), degree, contacts, radius:8 + 18*degree/top};
  });
  people = new Map(nodes.map(n => [n.id,n]));
  selected = drag = null;
  $('#scope').textContent = nodes.length + ' of ' + matches.length + ' matching people · ' +
    edges.length + (edges.length === 1 ? ' visible link' : ' visible links') +
    (links.size > matches.length ? ' · ' + (links.size - matches.length) + ' below minimum degree' : '');
  noNames = singleSource && !links.size && !activeRoles.size;
  if (noNames)
    $('#scope').textContent = archive.counts[singleSource] + ' archived · No names identified';
  map.replaceChildren();
  ranking.replaceChildren();
  plot.scrollTo(0,0);
  ranking.scrollTop = 0;
  render();
  highlight();
}

// Keep connected groups close in a serpentine grid for arbitrary subsets.
function grid(columns) {
  const order = [], seen = new Set();
  for (const node of nodes) {
    if (seen.has(node.id)) continue;
    const queue = [node.id];
    seen.add(node.id);
    for (const id of queue) {
      order.push(id);
      for (const contact of people.get(id).contacts) {
        if (!people.has(contact.id) || seen.has(contact.id)) continue;
        queue.push(contact.id);
        seen.add(contact.id);
      }
    }
  }
  const cols = Math.min(columns, Math.ceil(Math.sqrt(order.length * columns / 4)));
  const rows = Math.ceil(order.length / cols);
  return Object.fromEntries(order.map((id,i) => {
    const y = Math.floor(i / cols), x = i % cols;
    const size = Math.min(cols, order.length - y*cols);
    return [id, [((y%2 ? size-1-x : x) + .5 + (cols-size)/2)/cols, (y+.5)/rows]];
  }));
}

for (const [name, color] of roles) {
  const button = element(legend, 'button', name);
  button.style.setProperty('--dot', color);
  button.onclick = () => {
    if (archive) {
      if (activeRoles.has(name)) activeRoles.delete(name);
      else activeRoles.add(name);
      refresh();
      return;
    }
    selected = null;
    role = role === name ? null : name;
    highlight();
  };
  filters.set(name, button);
}
function render() {
  for (const e of edges) {
    e.line = svg(map, 'line', {stroke:'#7996ab','stroke-width':0.7 + .55 * e.weight});
    svg(e.line, 'title', {}).textContent = e.source + ' + ' + e.target + ' · Shared articles: ' + e.weight;
  }
  for (const [i, n] of nodes.entries()) {
    const button = element(ranking, 'button', '', 'person');
    element(button, 'small', String(i + 1).padStart(2,'0'));
    const avatar = element(button, 'span', n.id.split(/\s+/).map(w => w[0]).slice(0,2).join(''), 'avatar');
    avatar.style.color = n.color;
    avatar.style.background = n.color + '16';
    const text = element(button, 'span', n.id);
    element(text, 'span', n.role, 'role');
    element(button, 'b', n.degree);
    button.onclick = () => select(n);
    n.button = button;
    const g = n.group = svg(map, 'g', {tabindex:0, role:'button','aria-label':n.id + ', ' + n.role + ', connections: ' + n.degree});
    svg(g, 'title', {}).textContent = n.id + ' · ' + n.role + ' · Connections: ' + n.degree;
    const r = n.radius * .69;
    svg(g,'circle',{r:r + 4,fill:n.color,opacity:.13});
    svg(g,'circle',{r,fill:n.color,stroke:'white','stroke-width':2});
    const label = n.label = svg(g,'text',{'text-anchor':'middle',y:r + 15});
    label.textContent = n.id;
    g.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        select(n);
      }
    };
    g.onpointerdown = event => {
      if (!event.isPrimary || event.button) return;
      g.setPointerCapture(event.pointerId);
      drag = {n, x:event.clientX, y:event.clientY, moved:false};
    };
    g.onpointermove = event => {
      if (drag?.n !== n || !g.hasPointerCapture(event.pointerId)) return;
      if (!drag.moved && Math.hypot(event.clientX-drag.x,event.clientY-drag.y) < 5) return;
      drag.moved = true;
      const rect = map.getBoundingClientRect();
      n.x = Math.max(n.pad,Math.min(rect.width/zoom-n.pad,(event.clientX-rect.left)/zoom));
      n.y = Math.max(22,Math.min(rect.height/zoom-38,(event.clientY-rect.top)/zoom));
      draw();
    };
    g.onpointerup = event => {
      if (!event.isPrimary) return;
      if (drag && !drag.moved) select(n);
      drag = null;
    };
    g.onpointercancel = () => drag = null;
  }
}
function select(n) {
  selected = selected === n ? null : n;
  role = null;
  highlight();
}
const focusPanel = $('#focus');
function highlight() {
  for (const e of edges) e.line.style.opacity = role ? .09 : .42;
  for (const n of nodes) {
    const match = !role || role === n.role;
    n.group.style.opacity = match ? 1 : .12;
    n.button.hidden = !match;
    n.button.setAttribute('aria-pressed', selected === n);
  }
  for (const [name, button] of filters) button.setAttribute('aria-pressed', archive ? activeRoles.has(name) : role === name);
  $('.viewport').hidden = !!selected || !nodes.length;
  focusPanel.hidden = !selected;
  focusPanel.replaceChildren();
  if (selected) {
    const back = element(focusPanel,'button','← All people');
    back.onclick = () => {
      const previous = selected;
      select(previous);
      previous.group.focus();
    };
    const title = element(focusPanel,'h3',selected.id);
    title.style.borderColor = selected.color;
    element(focusPanel,'p',selected.role + ' · ' + selected.degree + ' connections in this selection');
    if (!selected.contacts.length) element(focusPanel,'p','No one else in this selection appears alongside this person.');
    const list = element(focusPanel,'div','','contacts');
    for (const contact of selected.contacts) {
      const other = people.get(contact.id);
      const row = element(list,other ? 'button' : 'div','','contact');
      row.style.setProperty('--dot',contact.color);
      const person = element(row,'span',contact.id);
      element(person,'span',contact.role,'role');
      element(row,'strong',contact.weight + (contact.weight === 1 ? ' article' : ' articles'));
      if (other) row.onclick = () => select(other);
    }
    focusPanel.scrollTop = 0;
    back.focus({preventScroll:true});
    if (graph.getBoundingClientRect().top < -100) graph.scrollIntoView({block:'start'});
    caption.textContent = 'Connections include people below the minimum degree or outside the display limit.';
  } else {
    caption.textContent = noNames ?
      'This source has coverage but no identified people to plot. Try another source.' : !nodes.length ? 'No matches. Select a source or reset filters. Set minimum degree to 0 to include people without connections.' : role ? role + ' · ' + nodes.filter(n => n.role === role).length +
      ' shown. Select the role again to clear.' : hint;
    if (plot.clientWidth) scale(1);
  }
}
function draw() {
  for (const n of nodes) n.group.setAttribute('transform','translate('+n.x+' '+n.y+')');
  for (const e of edges) {
    const a = people.get(e.source), b = people.get(e.target);
    for (const [k,v] of Object.entries({x1:a.x,y1:a.y,x2:b.x,y2:b.y})) e.line.setAttribute(k,v);
  }
}
function arrange() {
  const width = map.clientWidth;
  if (!width || !nodes.length) return;
  const key = Math.max(2, Math.min(6,Math.floor(width/130)));
  const original = layouts[key];
  const reuse = Object.keys(original).length === nodes.length && nodes.every(n => original[n.id]);
  const slots = reuse ? original : grid(key);
  const cols = reuse ? new Set(Object.values(slots).map(p => p[0])).size :
    Math.min(key, Math.ceil(Math.sqrt(nodes.length * key / 4)));
  const height = Math.ceil(nodes.length/cols) * (graph.classList.contains('expanded') ? 115 : 94);
  map.style.height = height + 'px';
  for (const n of nodes) {
    const [x,y] = slots[n.id];
    n.x = x * width;
    n.y = y * height - 6;
    n.label.removeAttribute('textLength');
    const size = Math.min(n.label.getComputedTextLength(),width/cols-9);
    n.label.setAttribute('textLength',size);
    n.label.setAttribute('lengthAdjust','spacingAndGlyphs');
    n.pad = size/2 + 2;
  }
  draw();
}
function scale(value) {
  zoom = Math.max(1,Math.min(2,value));
  map.style.zoom = zoom;
  // Keep the layout fixed when magnifying it.
  map.style.width = plot.clientWidth + 'px';
  arrange();
}
const [plus,minus,reset] = document.querySelectorAll('.tools button');
plus.onclick = () => scale(zoom+.25);
minus.onclick = () => scale(zoom-.25);
reset.onclick = () => {
  selected = role = null;
  plot.scrollTo(0,0);
  scale(1);
  highlight();
};
$('#expand').onclick = () => {
  const expanded = graph.classList.toggle('expanded');
  const title = expanded ? 'Collapse network' : 'Expand network';
  $('#expand').title = title;
  $('#expand').setAttribute('aria-label',title);
  scale(1);
};
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (graph.classList.contains('expanded')) $('#expand').click();
    else if (selected) focusPanel.querySelector("button").click();
    else reset.click();
  }
});
let lastWidth;
new ResizeObserver(() => {
  if (plot.clientWidth && plot.clientWidth !== lastWidth) {
    lastWidth = plot.clientWidth;
    scale(1);
  }
}).observe(plot);
if (archive) refresh();
else { render(); highlight(); }
function navigation() {
  for (const link of document.querySelectorAll('nav a'))
    link.classList.toggle('active',link.hash === (location.hash || '#overview'));
}
window.addEventListener('hashchange',navigation);
navigation();

// Decorative torus, separate from the evidence graph.
const canvas = $('.hero canvas');
if(canvas) new ResizeObserver(()=>{
  const w=canvas.clientWidth,h=canvas.clientHeight,ratio=Math.min(3,devicePixelRatio*1.5);
  canvas.width=w*ratio;canvas.height=h*ratio;
  const c=canvas.getContext('2d'),tau=Math.PI*2,scale=Math.min(w/634,h/510);
  c.scale(ratio,ratio);c.translate(w/2,h/2+14*scale);c.scale(scale,scale);
  function dot(x,y,r,color){
    c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,tau);c.fill();
  }
  for(let i=-15;i<=15;i++)for(let j=-10;j<=10;j++)dot(i*20,j*20,.8,'#26261d2c');
  c.rotate(-.34);
  const ink='#1e201e',accent='#f34a1e';
  for(let i=0;i<104;i++){
    const t=tau*i/104;
    c.beginPath();
    for(let j=0;j<=140;j++){
      const a=tau*j/140,r=152+88*Math.cos(a)+18*Math.sin(3*t+a);
      const x=r*Math.cos(t),y=r*Math.sin(t)*.59+86*Math.sin(a)+29*Math.sin(2*t+.7);
      if(j)c.lineTo(x,y);else c.moveTo(x,y);
    }
    c.closePath();c.lineWidth=1.05;c.strokeStyle='#f64b1de0';c.stroke();
  }
  function orbit(rx,ry,angle,offset,points){
    c.save();c.translate(0,offset);c.rotate(angle);
    c.beginPath();c.ellipse(0,0,rx,ry,0,0,tau);c.strokeStyle=ink;c.lineWidth=1;c.stroke();
    for(const [t,r,col] of points){
      const x=rx*Math.cos(t),y=ry*Math.sin(t);
      dot(x,y,r+2,'#f9f8f3');dot(x,y,r,col);
    }
    c.restore();
  }
  orbit(308,75,-.12,4,[[3.38,8,ink],[5.8,11,accent],[1.62,5,ink]]);
  orbit(280,147,.58,-6,[[.39,6,ink],[3.74,5,ink],[2.45,10,accent]]);
}).observe(canvas);
