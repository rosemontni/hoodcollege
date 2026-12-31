"""Deterministic, label-aware placement for the small public network."""
import json
from math import ceil, sqrt
from pathlib import Path
from string import Template

ROLE_COLORS = {
    "student": "#00867b", "student-athlete": "#346bd1", "faculty": "#8852bd",
    "administrator": "#d57122", "alumni": "#c3426a", "staff": "#557921",
    "coach": "#944335", "guest": "#137b9f", "person": "#687784",
}


def asset(filename):
    return Path(__file__).with_name(filename).read_text(encoding="utf-8")


def graph_html(model):
    count = len(model["nodes"])
    scope = f"Top {count} people by number of connections" if count else "No connections recorded yet"
    return Template(asset("graph.html")).substitute(scope=scope)


def model_json(model):
    return json.dumps(model).replace("<", r"\u003c")


def standalone(model):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hood College Connection Network</title><style>{asset('atlas.css')}</style></head>
<body><main class="wrap"><h1>Hood College network</h1><p>As of {model['run_date']}</p>
{graph_html(model)}</main>
<script type="application/json" id="model">{model_json(model)}</script>
<script>{asset('atlas.js')}</script></body></html>"""



def layout(names, edges, columns):
    """Start with connected groups, then swap slots to shorten weighted links."""
    neighbors = {name: {} for name in names}
    for edge in edges:
        a, b = edge["source"], edge["target"]
        neighbors[a][b] = neighbors[b][a] = edge["weight"]
    order = []
    visited = set()
    for name in neighbors:
        if name in visited:
            continue
        queue = [name]
        visited.add(name)
        for current in queue:
            order.append(current)
            for other in sorted(neighbors[current]):
                if other not in visited:
                    visited.add(other)
                    queue.append(other)

    count = len(order)
    cols = min(columns, max(1, ceil(sqrt(count * columns / 4))))
    rows = max(1, ceil(count / cols))
    slots = {}
    for i, name in enumerate(order):
        x, y = divmod(i, rows)
        size = min(rows, count - x * rows)
        if x % 2:
            y = size - y - 1
        slots[name] = (x, y + (rows - size) / 2 + (x % 2 - .5) * .27)

    def cost(name, position, exclude):
        x, y = position
        return sum(weight * ((slots[n][0] - x)**2 + (slots[n][1] - y)**2)
                   for n, weight in neighbors[name].items() if n != exclude)

    for _ in range(10):
        changed = False
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                p, q = slots[a], slots[b]
                if cost(a, q, b) + cost(b, p, a) + .001 < cost(a, p, b) + cost(b, q, a):
                    slots[a], slots[b] = q, p
                    changed = True
        if not changed:
            break
    return {n: [(x + .5) / cols, (y + .5) / rows] for n, (x, y) in slots.items()}
