"""Draw the README "What's new" chart: calls linked before and after, per measured project.

Writes docs/images/news-coverage-{light,dark}.svg, shared by both READMEs (they use the same images). The numbers come from the measurements
written in docs/JAVA.md, DART.md, GO.md, SWIFT.md and the README table; edit ROWS when they change.
Usage: python3 tools/news_chart.py
"""
from pathlib import Path

ROWS = [  # language, project, before %, after %
    ('Java', 'Commons Lang', 2.4, 99.0),
    ('Java', 'jsoup', 3.0, 99.1),
    ('Dart', 'Flutter app', 8.6, 98.7),
    ('Dart', 'Flutter framework', 2.2, 76.3),
    ('Go', 'chi', 60.0, 96.2),
    ('Go', 'cobra', 85.4, 94.3),
    ('Swift', 'Alamofire', 0.0, 80.9),
    ('Python', 'rich', 88.5, 94.6),
    ('Python', 'httpx', 71.4, 73.0),
    ('TypeScript', 'hono', 70.1, 71.9),
    ('TypeScript', 'zod', 19.0, 19.1),
]
TEXT = {
    'en': dict(title='Calls linked to the code they reach',
               subtitle='Measured call by call against each language’s compiler or type checker',
               before='before (1.9.0)', after='now', note='No wrong high-confidence edge in any project.',
               decimal='.'),
}
THEMES = {  # blue ramp: a recessive tint for "before", the series blue for "now"
    'light': dict(surface='#ffffff', text='#191919', muted='#666666', grid='#e6e6e6', before='#84b9f3', after='#257de0'),
    'dark': dict(surface='#191919', text='#efefef', muted='#9c9c9c', grid='#333333', before='#1757ac', after='#338ced'),
}
WIDTH, LEFT, TRACK, ROW, TOP = 760, 190, 400, 30, 96


def bar(x, y, width, height, fill):
    """A bar anchored at the baseline: square at the start, 4px rounded at the data end."""
    if width <= 0:
        return ''
    r = min(4, width / 2, height / 2)
    return (f'<path fill="{fill}" d="M{x},{y} h{width - r:.1f} a{r},{r} 0 0 1 {r},{r} v{height - 2 * r} '
            f'a{r},{r} 0 0 1 -{r},{r} h-{width - r:.1f} z"/>')


def number(value, decimal):
    return f'{value:.1f}'.replace('.', decimal) + '%'


def chart(language, theme):
    words, colors = TEXT[language], THEMES[theme]
    height = TOP + ROW * len(ROWS) + 56
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
           f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img" aria-labelledby="t d">',
           f'<title id="t">{words["title"]}</title>',
           '<desc id="d">' + '; '.join(f'{lang} {project}: {number(b, words["decimal"])} → {number(a, words["decimal"])}'
                                       for lang, project, b, a in ROWS) + '</desc>',
           f'<rect width="{WIDTH}" height="{height}" rx="8" fill="{colors["surface"]}"/>',
           f'<text x="24" y="34" font-size="17" font-weight="600" fill="{colors["text"]}">{words["title"]}</text>',
           f'<text x="24" y="56" font-size="12.5" fill="{colors["muted"]}">{words["subtitle"]}</text>']
    # legend
    lx = LEFT
    for label, key in ((words['before'], 'before'), (words['after'], 'after')):
        out.append(f'<rect x="{lx}" y="68" width="12" height="12" rx="2" fill="{colors[key]}"/>')
        out.append(f'<text x="{lx + 18}" y="78.5" font-size="12" fill="{colors["text"]}">{label}</text>')
        lx += 18 + 7.2 * len(label) + 24
    # grid and axis
    for tick in (0, 25, 50, 75, 100):
        x = LEFT + TRACK * tick / 100
        out.append(f'<line x1="{x}" y1="{TOP - 6}" x2="{x}" y2="{TOP + ROW * len(ROWS)}" stroke="{colors["grid"]}" stroke-width="1"/>')
        out.append(f'<text x="{x}" y="{TOP + ROW * len(ROWS) + 16}" font-size="11" text-anchor="middle" fill="{colors["muted"]}">{tick}%</text>')
    previous = None
    for index, (lang, project, before, after) in enumerate(ROWS):
        y = TOP + ROW * index
        if lang != previous:
            out.append(f'<text x="24" y="{y + 15}" font-size="12.5" font-weight="600" fill="{colors["text"]}">{lang}</text>')
            previous = lang
        out.append(f'<text x="{LEFT - 10}" y="{y + 15}" font-size="12.5" text-anchor="end" fill="{colors["text"]}">{project}</text>')
        out.append(bar(LEFT, y + 3, TRACK * before / 100, 8, colors['before']))
        out.append(bar(LEFT, y + 13, TRACK * after / 100, 8, colors['after']))   # 2px surface gap between the bars
        out.append(f'<text x="{LEFT + TRACK + 16}" y="{y + 15}" font-size="12.5" fill="{colors["muted"]}">'
                   f'{number(before, words["decimal"])} → <tspan font-weight="600" fill="{colors["text"]}">'
                   f'{number(after, words["decimal"])}</tspan></text>')
    out.append(f'<text x="24" y="{height - 14}" font-size="12" fill="{colors["muted"]}">{words["note"]}</text>')
    out.append('</svg>')
    return '\n'.join(line for line in out if line) + '\n'


def main():
    folder = Path(__file__).resolve().parents[1] / 'docs/images'
    for language in TEXT:
        for theme in THEMES:
            (folder / f'news-coverage-{theme}.svg').write_text(chart(language, theme))


if __name__ == '__main__':
    main()
