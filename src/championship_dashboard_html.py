"""Render an existing WFSC championship dashboard to standalone HTML."""
import base64
import html
import re
from pathlib import Path
import pandas as pd
import webbrowser

ORDER = ('pursuit','handicap','women','junior','albacore','comet','enterprise','gp14','laser','menagerie','supernova','personal_handicap')
NAMES = {'women': "Women's",'junior': 'Junior','personal_handicap': 'Personal Handicap','gp14': 'GP14','gold': 'Gold Fleet','silver': 'Silver Fleet','bronze': 'Bronze Fleet'}
SCORE = re.compile(r'^\(?([0-9]+)(?: (DNC|DNS|DNF|RET|DSQ))?\)?$')


def label(key):
    return NAMES.get(key, key.title())


def table_html(frame, scores=True):
    private = ('identity','competitor_id','helm_key')
    df = frame.drop(columns=[x for x in private if x in frame.columns]).copy()
    standard = {'Pos.','Boat','Sail Number','Helm','Crew','Total Score','Net Score','Starting PY','Current Personal PY','Change'}
    for column in df.columns:
        values = []
        for value in df[column]:
            if pd.isna(value):
                values.append('')
                continue
            text = str(value)
            safe = html.escape(text)
            if scores and column not in standard:
                match = SCORE.fullmatch(text.strip())
                if match and not text.startswith('(') and not match.group(2):
                    color = {'1':'gold','2':'silver','3':'bronze'}.get(match.group(1))
                    if color:
                        safe = '<span class="'+color+'">'+safe+'</span>'
            values.append(safe)
        df[column] = values
    return df.to_html(index=False,escape=False,border=0)


def write_championship_dashboard_html(dashboard, output_path, logo_path='img/club_logo.jpg'):
    """Write offline HTML, returning its path; scoring data remain untouched."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True,exist_ok=True)
    logo = Path(logo_path)
    logo_html = ''
    if logo.is_file():
        mime = 'image/png' if logo.suffix.lower()=='.png' else 'image/jpeg'
        data = base64.b64encode(logo.read_bytes()).decode('ascii')
        logo_html = '<img class="logo" alt="Club logo" src="data:'+mime+';base64,'+data+'">'
    navigation = []
    panels = []

    for period in (
        'overall',
        'spring',
        'autumn',
        'wednesday',
        'special',
        'opens',
    ):

        if period == 'opens':

            entries = dashboard.get('opens', {})

            keys = sorted(
                entries,
                key=lambda key: entries[key].get(
                    'date', '9999-12-31'
                ),
            )

            buttons = []

            for key in keys:
                title = entries[key].get(
                    'title',
                    label(key),
                )

                buttons.append(
                    '<button disabled title="'
                    + html.escape(
                        entries[key].get('date', ''),
                        quote=True,
                    )
                    + '">'
                    + html.escape(title)
                    + '</button>'
                )

            navigation.append(
                '<div class="nav-row">'
                '<strong>Opens</strong>'
                '<div class="buttons">'
                + ''.join(buttons)
                + '</div></div>'
            )

            continue

        if period == 'special':

            entries = dashboard.get('special', {})

            config_order = dashboard.get(
                'special_order', {}
            )

            keys = sorted(
                entries,
                key=lambda key: config_order.get(
                    key,
                    '9999-12-31',
                ),
            )

        elif period == 'wednesday':

            entries = dashboard.get('wednesday', {})

            keys = [
                'pursuit',
                'gold',
                'silver',
                'bronze',
            ]

        else:

            entries = dashboard[
                'periods'
            ].get(period, {})

            keys = [
                x for x in ORDER
                if x in entries
                or (
                    x == 'personal_handicap'
                    and period == 'overall'
                )
            ]

        buttons = []

        for key in keys:

            result = entries.get(key)

            title = (
                result.get('title', label(key))
                if result
                else label(key)
            )

            ident = period + '-' + key

            if result is None:

                buttons.append(
                    '<button disabled>'
                    + html.escape(title)
                    + '</button>'
                )

                continue

            if result.get('status') in (
                'no_results',
                'not_configured',
            ):

                buttons.append(
                    '<button disabled>'
                    + html.escape(title)
                    + '</button>'
                )

            else:

                buttons.append(
                    '<button data-target="'
                    + ident
                    + '">'
                    + html.escape(title)
                    + '</button>'
                )

            status = result.get(
                'status',
                'compiled',
            )

            if status != 'compiled':

                content = (
                    '<p>'
                    + (
                        'Not configured yet.'
                        if status == 'not_configured'
                        else
                        'No results available for '
                        'the configured dates.'
                    )
                    + '</p>'
                )

            else:

                summary = result['summary']

                detail = ' | '.join(
                    k.title() + ': ' + str(summary[k])
                    for k in (
                        'races',
                        'entries',
                        'discards',
                    )
                    if k in summary
                )

                content = (
                    '<p class="details">'
                    + html.escape(detail)
                    + '</p><div class="scroll">'
                    + table_html(
                        result['standings']
                    )
                    + '</div>'
                )

                if (
                    key == 'personal_handicap'
                    and 'ledger' in result
                    and 'current_pys' in result
                ):

                    from personal_handicap import (
                        build_current_py_table,
                    )

                    current = build_current_py_table(
                        result['ledger'],
                        result['current_pys'],
                    )

                    content += (
                        '<h2>Current Personal PY</h2>'
                        '<div class="scroll">'
                        + table_html(current, False)
                        + '</div>'
                    )

            panels.append(
                '<section class="panel" id="'
                + ident
                + '" hidden><h2>'
                + html.escape(
                    period.title() + ' | ' + title
                )
                + '</h2>'
                + content
                + '</section>'
            )

        row_title = (
            'Other'
            if period == 'special'
            else period.title()
        )

        navigation.append(
            '<div class="nav-row">'
            '<strong>'
            + row_title
            + '</strong>'
            '<div class="buttons">'
            + ''.join(buttons)
            + '</div></div>'
        )

    css = """
    body{font-family:Arial,sans-serif;margin:30px;color:#243242}header{display:flex;justify-content:space-between;align-items:flex-start}
    .logo{width:120px}.nav-row{display:flex;gap:12px;border-bottom:1px solid #ddd;padding:8px 0}.nav-row strong{min-width:70px;padding-top:7px}
    .buttons{display:flex;flex-wrap:wrap;gap:5px}button{padding:7px 10px;border:1px solid #cbd5e1;background:#eef3f8;color:#003366;border-radius:5px;cursor:pointer}
    button.active{background:#003366;color:white}button:disabled{opacity:.4;cursor:default}.scroll{overflow-x:auto}
    table{border-collapse:collapse;margin:12px 0 28px;white-space:nowrap}
    th:nth-child(n+6){white-space:normal;min-width:75px;max-width:90px;text-align:center}th,td{border:1px solid #ccc;padding:6px}th{background:#003366;color:white}
    tbody tr:nth-child(even){background:#f5f5f5}.gold,.silver,.bronze{display:block;margin:-6px;padding:6px;text-align:center;font-weight:bold}
    .gold{background:#ffd700}.silver{background:#c0c0c0}.bronze{background:#cd7f32}.details{color:#475569}
    @media(max-width:700px){body{margin:12px}.nav-row{display:block}.nav-row strong{display:block;margin-bottom:8px}}
    """
    script = """
    const buttons=[...document.querySelectorAll('button[data-target]')];
    function show(id){document.querySelectorAll('.panel').forEach(p=>p.hidden=p.id!==id);buttons.forEach(b=>b.classList.toggle('active',b.dataset.target===id));}
    buttons.forEach(b=>b.addEventListener('click',()=>show(b.dataset.target)));
    if(buttons.length)show(buttons[0].dataset.target);
    """
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>WFSC Championships</title><style>'+css+'</style></head><body><header><h1>WFSC Championships | '+html.escape(str(dashboard['season']))+'</h1>'+logo_html+'</header>'
            '<nav>'+''.join(navigation)+'</nav><main>'+''.join(panels)+'</main><script>'+script+'</script></body></html>')
    output_path.write_text(page, encoding="utf-8")

    webbrowser.open(
        output_path.resolve().as_uri()
    )

    return output_path