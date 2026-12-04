"""Draw the README "What's new" chart: the share of calls code-graph links, per measured project.

Writes docs/images/news-coverage-{light,dark}.svg, shared by both READMEs (they use the same images). The
numbers are the measurements written in docs/JAVA.md, DART.md, GO.md, SWIFT.md and the README table:
edit ROWS when they change. Usage: python3 tools/news_chart.py
"""
from pathlib import Path

ROWS = [  # language, project, share of the calls the compiler binds to project code that code-graph links
    ('Java', 'Commons Lang', 99.0),
    ('Java', 'jsoup', 99.1),
    ('Dart', 'Flutter app', 98.7),
    ('Dart', 'Flutter framework', 88.8),
    ('Go', 'chi', 96.2),
    ('Go', 'cobra', 94.3),
    ('Swift', 'Alamofire', 84.5),
    ('Python', 'rich', 94.6),
    ('Python', 'httpx', 97.3),
    ('TypeScript', 'hono', 87.9),
    ('TypeScript', 'zod', 80.0),
    ('JavaScript', 'express', 97.6),
    ('JavaScript', 'axios', 90.2),
    ('PHP', 'monolog', 94.4),
    ('PHP', 'Slim', 97.5),
]
TEXT = dict(title='Calls linked to the code they reach',
            subtitle='Measured call by call against each language’s compiler or type checker',
            note='No wrong high-confidence edge in any project.')
THEMES = {
    'light': dict(surface='#ffffff', text='#191919', muted='#666666', grid='#e6e6e6', bar='#257de0'),
    'dark': dict(surface='#191919', text='#efefef', muted='#9c9c9c', grid='#333333', bar='#338ced'),
}
WIDTH, LEFT, TRACK, ROW, TOP = 760, 190, 440, 26, 78


def bar(x, y, width, height, fill):
    """A bar anchored at the baseline: square at the start, 4px rounded at the data end."""
    if width <= 0:
        return ''
    r = min(4, width / 2, height / 2)
    return (f'<path fill="{fill}" d="M{x},{y} h{width - r:.1f} a{r},{r} 0 0 1 {r},{r} v{height - 2 * r} '
            f'a{r},{r} 0 0 1 -{r},{r} h-{width - r:.1f} z"/>')


def chart(theme):
    colors = THEMES[theme]
    height = TOP + ROW * len(ROWS) + 56
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
           f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img" aria-labelledby="t d">',
           f'<title id="t">{TEXT["title"]}</title>',
           '<desc id="d">' + '; '.join(f'{lang} {project}: {value:.1f}%' for lang, project, value in ROWS) + '</desc>',
           f'<rect width="{WIDTH}" height="{height}" rx="8" fill="{colors["surface"]}"/>',
           f'<text x="24" y="34" font-size="17" font-weight="600" fill="{colors["text"]}">{TEXT["title"]}</text>',
           f'<text x="24" y="56" font-size="12.5" fill="{colors["muted"]}">{TEXT["subtitle"]}</text>']
    for tick in (0, 25, 50, 75, 100):
        x = LEFT + TRACK * tick / 100
        out.append(f'<line x1="{x}" y1="{TOP - 6}" x2="{x}" y2="{TOP + ROW * len(ROWS)}" stroke="{colors["grid"]}" stroke-width="1"/>')
        out.append(f'<text x="{x}" y="{TOP + ROW * len(ROWS) + 16}" font-size="11" text-anchor="middle" fill="{colors["muted"]}">{tick}%</text>')
    previous = None
    for index, (lang, project, value) in enumerate(ROWS):
        y = TOP + ROW * index
        if lang != previous:
            out.append(f'<text x="24" y="{y + 14}" font-size="12.5" font-weight="600" fill="{colors["text"]}">{lang}</text>')
            previous = lang
        out.append(f'<text x="{LEFT - 10}" y="{y + 14}" font-size="12.5" text-anchor="end" fill="{colors["text"]}">{project}</text>')
        out.append(bar(LEFT, y + 4, TRACK * value / 100, 12, colors['bar']))
        out.append(f'<text x="{LEFT + TRACK + 14}" y="{y + 14}" font-size="12.5" font-weight="600" fill="{colors["text"]}">{value:.1f}%</text>')
    out.append(f'<text x="24" y="{height - 14}" font-size="12" fill="{colors["muted"]}">{TEXT["note"]}</text>')
    out.append('</svg>')
    return '\n'.join(line for line in out if line) + '\n'


def main():
    folder = Path(__file__).resolve().parents[1] / 'docs/images'
    for theme in THEMES:
        (folder / f'news-coverage-{theme}.svg').write_text(chart(theme))


if __name__ == '__main__':
    main()
