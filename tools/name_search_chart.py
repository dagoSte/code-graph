"""Draw the README comparison chart: one right answer per call, code-graph against searching by name.

Reads benchmarks/name-search-comparison.json (benchmarks/name_search.py) and writes
docs/images/name-search-{light,dark}.svg, shared by both READMEs. Usage: python3 tools/name_search_chart.py
"""
import json
from html import escape
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / 'benchmarks/name-search-comparison.json'
TEXT = dict(title='One right answer per call',
            subtitle='Share of the calls the compiler binds to project code, same calls and answers for both',
            graph='code-graph: certain edge, and right',
            name='Search by name: only the right function proposed',
            note='code-graph has no wrong certain edge in any project; searching by name proposes up to 25 candidates per call.')
THEMES = {
    'light': dict(surface='#ffffff', text='#191919', muted='#666666', grid='#e6e6e6', graph='#257de0', name='#a3a3a3'),
    'dark': dict(surface='#191919', text='#efefef', muted='#9c9c9c', grid='#333333', graph='#338ced', name='#6e6e6e'),
}
WIDTH, LEFT, TRACK, ROW, BAR, TOP = 760, 210, 420, 34, 11, 104


def bar(x, y, width, height, fill):
    """A bar anchored at the baseline: square at the start, rounded at the data end."""
    if width <= 0:
        return ''
    r = min(3, width / 2, height / 2)
    return (f'<path fill="{fill}" d="M{x},{y} h{width - r:.1f} a{r},{r} 0 0 1 {r},{r} v{height - 2 * r} '
            f'a{r},{r} 0 0 1 -{r},{r} h-{width - r:.1f} z"/>')


def chart(rows, theme):
    colors = THEMES[theme]
    height = TOP + ROW * len(rows) + 54
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
           f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img" aria-labelledby="t d">',
           f'<title id="t">{TEXT["title"]}</title>',
           '<desc id="d">' + escape('; '.join(
               f"{r['project']}: code-graph {r['code_graph_high_pct']:.1f}%, search by name {r['name_only_the_target_pct']:.1f}%"
               for r in rows)) + '</desc>',
           f'<rect width="{WIDTH}" height="{height}" rx="8" fill="{colors["surface"]}"/>',
           f'<text x="24" y="34" font-size="17" font-weight="600" fill="{colors["text"]}">{TEXT["title"]}</text>',
           f'<text x="24" y="56" font-size="12.5" fill="{colors["muted"]}">{TEXT["subtitle"]}</text>']
    for index, key in enumerate(('graph', 'name')):
        x = 24 + index * 250
        out.append(f'<rect x="{x}" y="70" width="11" height="11" rx="2" fill="{colors[key]}"/>')
        out.append(f'<text x="{x + 17}" y="80" font-size="12" fill="{colors["muted"]}">{escape(TEXT[key])}</text>')
    bottom = TOP + ROW * len(rows)
    for tick in (0, 25, 50, 75, 100):
        x = LEFT + TRACK * tick / 100
        out.append(f'<line x1="{x}" y1="{TOP - 6}" x2="{x}" y2="{bottom - 6}" stroke="{colors["grid"]}" stroke-width="1"/>')
        out.append(f'<text x="{x}" y="{bottom + 10}" font-size="11" text-anchor="middle" fill="{colors["muted"]}">{tick}%</text>')
    for index, row in enumerate(rows):
        y = TOP + ROW * index
        out.append(f'<text x="{LEFT - 10}" y="{y + 10}" font-size="12.5" text-anchor="end" fill="{colors["text"]}">'
                   f'{escape(row["project"])}</text>')
        out.append(f'<text x="{LEFT - 10}" y="{y + 23}" font-size="11" text-anchor="end" fill="{colors["muted"]}">'
                   f'{escape(row["language"])}</text>')
        for offset, (key, value) in enumerate((('graph', row['code_graph_high_pct']), ('name', row['name_only_the_target_pct']))):
            top = y + offset * (BAR + 2)
            width = TRACK * value / 100
            out.append(bar(LEFT, top, width, BAR, colors[key]))
            weight = ' font-weight="600"' if key == 'graph' else ''
            out.append(f'<text x="{LEFT + width + 6:.1f}" y="{top + 9.5}" font-size="11"{weight} fill="{colors["text"]}">'
                       f'{value:.1f}%</text>')
    out.append(f'<text x="24" y="{height - 14}" font-size="12" fill="{colors["muted"]}">{escape(TEXT["note"])}</text>')
    out.append('</svg>')
    return '\n'.join(line for line in out if line) + '\n'


def main():
    rows = sorted(json.loads(RESULTS.read_text())['rows'], key=lambda r: -r['code_graph_high_pct'])
    for theme in THEMES:
        (REPO / f'docs/images/name-search-{theme}.svg').write_text(chart(rows, theme))


if __name__ == '__main__':
    main()
