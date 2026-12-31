from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from .network import ROLE_COLORS, layout, standalone
from hood_pipeline.domain.models import SummaryPoint, WeeklyConnection


ROLE_LABELS = {
    "administrator": "Administrators",
    "faculty": "Faculty",
    "staff": "Staff",
    "alumni": "Alumni",
    "student": "Students",
    "student-athlete": "Student-Athletes",
    "coach": "Coaches",
    "guest": "Guests / External Partners",
    "person": "Unclassified People",
}

ROLE_ORDER = [
    "student",
    "student-athlete",
    "faculty",
    "staff",
    "administrator",
    "alumni",
    "coach",
    "guest",
    "person",
]


PERSON_ROLES = {
    "student": "Student", "student-athlete": "Student-athlete", "faculty": "Faculty",
    "administrator": "Administrator", "alumni": "Alumni", "staff": "Staff",
    "coach": "Coach", "guest": "Guest / external partner", "person": "Unclassified",
}


class SummaryArtifactsWriter:
    def __init__(self, summary_dir: Path) -> None:
        self.summary_dir = summary_dir

    def write_summary(
        self,
        points: list[SummaryPoint],
        connection_graph_name: str | None = None,
        connection_graph_html_name: str | None = None,
    ) -> tuple[str, str]:
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = self.summary_dir / "discovery-summary.md"
        graph_path = self.summary_dir / "discovery-growth.svg"
        roles = self._ordered_roles(points)
        markdown_path.write_text(
            self._render_markdown(
                points,
                roles,
                graph_path.name,
                connection_graph_name,
                connection_graph_html_name,
            ),
            encoding="utf-8",
        )
        graph_path.write_text(
            self._render_svg(points, roles),
            encoding="utf-8",
        )
        return str(markdown_path), str(graph_path)

    def write_connection_network_graph(
        self,
        run_date: date,
        connections: list[WeeklyConnection],
        max_people: int = 25,
        roles: dict[str, str] | None = None,
    ) -> str:
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        graph_path = self.summary_dir / "connection-network.svg"
        graph_path.write_text(
            self._render_connection_network_svg(run_date, connections, max_people, roles),
            encoding="utf-8",
        )
        return str(graph_path)

    def write_connection_network_html(
        self,
        run_date: date,
        connections: list[WeeklyConnection],
        max_people: int = 25,
        roles: dict[str, str] | None = None,
    ) -> str:
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        html_path = self.summary_dir / "connection-network.html"
        html_path.write_text(
            standalone(self._connection_network_model(run_date, connections, max_people, roles)),
            encoding="utf-8",
        )
        return str(html_path)

    def _ordered_roles(self, points: list[SummaryPoint]) -> list[str]:
        present = {role for point in points for role in point.counts_by_role}
        ordered = [role for role in ROLE_ORDER if role in present]
        ordered.extend(sorted(role for role in present if role not in ordered))
        return ordered

    def _render_markdown(
        self,
        points: list[SummaryPoint],
        roles: list[str],
        graph_name: str,
        connection_graph_name: str | None,
        connection_graph_html_name: str | None,
    ) -> str:
        lines = [
            "# Discovery Summary",
            "",
            "This table shows cumulative distinct people discovered by first-seen date.",
            "",
            f"![Discovery growth]({graph_name})",
            "",
        ]
        if connection_graph_name:
            lines.extend(
                [
                    "## Connection Network",
                    "",
                    "This graph shows the top 25 people with the highest cumulative connection degree.",
                    "",
                    f"![Connection network]({connection_graph_name})",
                    "",
                ]
            )
            if connection_graph_html_name:
                lines.extend(
                    [
                        f"Interactive file: `{connection_graph_html_name}`",
                        "",
                    ]
                )
        headers = ["Date"] + [ROLE_LABELS.get(role, role.title()) for role in roles] + ["Total"]
        separator = ["---"] * len(headers)
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(separator) + " |")

        if not points:
            lines.append("| No data yet |" + " |".join("" for _ in headers[1:]))
            return "\n".join(lines) + "\n"

        for point in points:
            row = [point.run_date.isoformat()]
            for role in roles:
                row.append(str(point.counts_by_role.get(role, 0)))
            row.append(str(point.total))
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")
        return "\n".join(lines) + "\n"

    def _render_svg(self, points: list[SummaryPoint], roles: list[str]) -> str:
        width = 1100
        height = 600
        left = 80
        right = 210
        top = 50
        bottom = 80
        plot_width = width - left - right
        plot_height = height - top - bottom
        all_roles = ["total"] + roles
        max_value = max([point.total for point in points] + [1]) if points else 1
        tick_count = min(5, max_value)
        tick_values = sorted(set(int(round(max_value * step / max(tick_count, 1))) for step in range(tick_count + 1)))
        tick_values[0] = 0

        def x_for(index: int) -> float:
            if len(points) <= 1:
                return left + plot_width / 2
            return left + (plot_width * index / (len(points) - 1))

        def y_for(value: int) -> float:
            return top + plot_height - ((value / max_value) * plot_height)

        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="80" y="28" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="700" fill="#111827">Discovery Growth</text>',
            '<text x="80" y="46" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#6b7280">Cumulative distinct people discovered by role over time</text>',
        ]

        for value in tick_values:
            y = y_for(value)
            lines.append(
                f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_width}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>'
            )
            lines.append(
                f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#6b7280">{value}</text>'
            )

        lines.append(
            f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_height}" stroke="#111827" stroke-width="1.5"/>'
        )
        lines.append(
            f'<line x1="{left}" y1="{top + plot_height}" x2="{left + plot_width}" y2="{top + plot_height}" stroke="#111827" stroke-width="1.5"/>'
        )

        tick_indices = {round(i * (len(points) - 1) / 9) for i in range(10)}
        for index, point in enumerate(points):
            if index not in tick_indices:
                continue
            x = x_for(index)
            lines.append(
                f'<text x="{x:.1f}" y="{top + plot_height + 20}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#6b7280">{point.run_date.isoformat()}</text>'
            )

        series = []
        for role in all_roles:
            values = [point.total if role == "total" else point.counts_by_role.get(role, 0) for point in points]
            series.append((role, values))

        for index, (role, values) in enumerate(series):
            color = "#111827" if role == "total" else ROLE_COLORS.get(role, ROLE_COLORS["person"])
            points_attr = " ".join(
                f"{x_for(i):.1f},{y_for(value):.1f}" for i, value in enumerate(values)
            )
            if points_attr:
                lines.append(
                    f'<polyline fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" points="{points_attr}"/>'
                )
            for i, value in enumerate(values):
                lines.append(
                    f'<circle cx="{x_for(i):.1f}" cy="{y_for(value):.1f}" r="3.5" fill="{color}"/>'
                )

        legend_x = left + plot_width + 24
        legend_y = top + 24
        for index, role in enumerate(all_roles):
            color = "#111827" if role == "total" else ROLE_COLORS.get(role, ROLE_COLORS["person"])
            y = legend_y + index * 22
            label = "Total" if role == "total" else ROLE_LABELS.get(role, role.title())
            lines.append(f'<line x1="{legend_x}" y1="{y}" x2="{legend_x + 18}" y2="{y}" stroke="{color}" stroke-width="3"/>')
            lines.append(
                f'<text x="{legend_x + 26}" y="{y + 4}" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#111827">{label}</text>'
            )

        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def _render_connection_network_svg(
        self,
        run_date: date,
        connections: list[WeeklyConnection],
        max_people: int,
        roles: dict[str, str] | None = None,
    ) -> str:
        model = self._connection_network_model(run_date, connections, max_people, roles)
        width = 1200
        height = 900
        padding = 85
        network_width = width - padding * 2
        network_height = height - padding * 2 - 60

        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="80" y="32" font-family="Segoe UI, Arial, sans-serif" font-size="24" font-weight="700" fill="#111827">Connection Network</text>',
            (
                f'<text x="80" y="52" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#6b7280">'
                f'Top {model["shown_count"]} people by cumulative connection degree through {run_date.isoformat()}'
                "</text>"
            ),
        ]

        if not model["nodes"]:
            lines.extend(
                [
                    '<text x="80" y="120" font-family="Segoe UI, Arial, sans-serif" font-size="14" fill="#6b7280">No cumulative people connections are available yet.</text>',
                    "</svg>",
                ]
            )
            return "\n".join(lines) + "\n"

        lines.append(
            f'<rect x="{padding - 20}" y="{padding + 20}" width="{network_width + 40}" height="{network_height + 40}" rx="24" fill="#f8fafc" stroke="#e5e7eb"/>'
        )

        for edge in model["edges"]:
            lines.append(
                f'<line x1="{edge["x1"]:.1f}" y1="{edge["y1"]:.1f}" x2="{edge["x2"]:.1f}" y2="{edge["y2"]:.1f}" '
                f'stroke="#94a3b8" stroke-width="{edge["stroke_width"]:.2f}" stroke-linecap="round" opacity="{edge["opacity"]:.2f}"/>'
            )

        for node in model["nodes"]:
            x = float(node["x"])
            y = float(node["y"])
            radius = float(node["radius"])
            fill = str(node["color"])
            lines.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{fill}" stroke="#ffffff" stroke-width="2"/>'
            )
            label = str(node["id"])
            fit = ' textLength="185" lengthAdjust="spacingAndGlyphs"' if len(label) > 23 else ""
            lines.append(
                f'<text x="{x:.1f}" y="{y + radius + 18:.1f}" text-anchor="middle"{fit} '
                f'paint-order="stroke" stroke="white" stroke-width="4" font-family="Segoe UI, Arial, sans-serif" '
                f'font-size="15" fill="#102a40">{self._escape_xml(label)}</text>'
            )

        roles_shown = {node["role"]: node["color"] for node in model["nodes"]}
        for index, (role, color) in enumerate(sorted(roles_shown.items())):
            x = 100 + index % 5 * 210
            y = 134 + index // 5 * 24
            lines.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{color}"/>')
            lines.append(f'<text x="{x + 13}" y="{y + 5}" font-family="Arial" font-size="14">{role}</text>')
        lines.append('<text x="85" y="840" font-family="Arial" font-size="15">Circle size shows total connections. Line width shows shared articles.</text>')
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def _connection_network_model(
        self,
        run_date: date,
        connections: list[WeeklyConnection],
        max_people: int,
        roles: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        degree_by_name: dict[str, int] = {}
        for connection in connections:
            degree_by_name[connection.left_name] = degree_by_name.get(connection.left_name, 0) + 1
            degree_by_name[connection.right_name] = degree_by_name.get(connection.right_name, 0) + 1

        selected_names = [
            name
            for name, _ in sorted(
                degree_by_name.items(),
                key=lambda item: (-item[1], item[0]),
            )[:max_people]
        ]
        selected_set = set(selected_names)
        selected_connections = [
            connection
            for connection in connections
            if connection.left_name in selected_set and connection.right_name in selected_set
        ]

        roles = roles or {}
        links = [{"source": c.left_name, "target": c.right_name, "weight": c.supporting_article_count}
                 for c in selected_connections]
        layouts = {str(cols): layout(selected_names, links, cols)
                   for cols in range(2, 7)}
        positions = {name: (85 + x * 1030, 180 + y * 580) for name, (x, y) in layouts["5"].items()}

        max_degree = max([degree_by_name[name] for name in selected_names] + [1])
        max_weight = max([item.supporting_article_count for item in selected_connections] + [1])

        contacts = {name: [] for name in selected_names}
        for link in connections:
            for a, b in ((link.left_name, link.right_name), (link.right_name, link.left_name)):
                if a in contacts:
                    contacts[a].append({
                        "id": b, "weight": link.supporting_article_count,
                        "role": PERSON_ROLES.get(roles.get(b), "Unclassified"),
                        "color": ROLE_COLORS.get(roles.get(b), ROLE_COLORS["person"]),
                    })

        nodes = []
        for name in selected_names:
            degree = degree_by_name[name]
            radius = 8 + (18 * degree / max_degree)
            x, y = positions[name]
            nodes.append(
                {
                    "id": name,
                    "degree": degree,
                    "contacts": contacts[name],
                    "radius": round(radius, 2),
                    "x": round(x, 2),
                    "y": round(y, 2),
                    "role": PERSON_ROLES.get(roles.get(name), "Unclassified"),
                    "color": ROLE_COLORS.get(roles.get(name), ROLE_COLORS["person"]),
                }
            )

        edges = []
        for connection in selected_connections:
            left_x, left_y = positions[connection.left_name]
            right_x, right_y = positions[connection.right_name]
            edges.append(
                {
                    "source": connection.left_name,
                    "target": connection.right_name,
                    "weight": connection.supporting_article_count,
                    "stroke_width": round(1.2 + (2.8 * connection.supporting_article_count / max_weight), 2),
                    "opacity": round(0.22 + (0.38 * connection.supporting_article_count / max_weight), 2),
                    "x1": round(left_x, 2),
                    "y1": round(left_y, 2),
                    "x2": round(right_x, 2),
                    "y2": round(right_y, 2),
                }
            )

        return {
            "run_date": run_date.isoformat(),
            "max_people": max_people,
            "shown_count": len(selected_names),
            "nodes": nodes,
            "layouts": layouts,
            "edges": edges,
        }

    def _escape_xml(self, value: str) -> str:
        return (
            value.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
