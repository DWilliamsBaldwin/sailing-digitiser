#!/usr/bin/env python3

from datetime import datetime
from pathlib import Path
import argparse
import base64
import webbrowser

import pandas as pd

from series_compiler import (
    build_tiebreak_key,
    calculate_series_net_score,
    get_discard_count,
    get_discard_indices,
)

from handicap_calculator import (
    calculate_corrected_time,
)


EXCLUDED_STATUSES = {
    "DNC",
    "DNS",
    "DNF",
    "RET",
    "DSQ",
}


def normalise_status(value):
    if pd.isna(value):
        return ""

    return str(
        value
    ).strip().upper()


def parse_race_file(path):
    """
    Extract date and race number from names such as:

    Race2_HAND_29112026_results.xlsx
    """
    parts = path.stem.split("_")

    if len(parts) < 4:
        raise ValueError(
            f"Unexpected race filename: {path.name}"
        )

    race_name = parts[0]
    race_type = parts[1]
    date_text = parts[2]

    if race_type != "HAND":
        raise ValueError(
            f"Not a HAND result: {path.name}"
        )

    if not race_name.lower().startswith(
        "race"
    ):
        raise ValueError(
            f"Unexpected race name: {race_name}"
        )

    number_text = race_name[4:]

    if not number_text.isdigit():
        raise ValueError(
            f"Invalid race number: {race_name}"
        )

    race_number = int(
        number_text
    )

    race_date = datetime.strptime(
        date_text,
        "%d%m%Y",
    ).date()

    return (
        race_date,
        race_number,
    )


def discover_handicap_races(
    results_dir,
    start_date,
    end_date,
    sundays_only=True,
):
    """
    Locate HAND result workbooks in deterministic
    date/race-number order within an explicit date range.
    """
    found = []

    for path in Path(
        results_dir
    ).glob(
        "Race*_HAND_*_results.xlsx"
    ):

        try:
            race_date, race_number = (
                parse_race_file(
                    path
                )
            )

        except ValueError:
            continue

        if not (
            start_date
            <= race_date
            <= end_date
        ):
            continue

        # Monday=0, Sunday=6.
        if (
            sundays_only
            and race_date.weekday() != 6
        ):
            continue

        found.append(
            (
                race_date,
                race_number,
                path,
            )
        )

    found.sort(
        key=lambda item: (
            item[0],
            item[1],
        )
    )

    return found


def is_adjustment_eligible(
    status,
    corrected_time,
):
    status = normalise_status(
        status
    )

    if status in EXCLUDED_STATUSES:
        return False

    return pd.notna(
        corrected_time
    )


def split_into_thirds(
    ordered_competitor_ids,
):
    """
    Keep top and bottom groups symmetrical and assign
    any remainder to the middle.

    With fewer than three eligible finishers, no PY
    adjustments are made.
    """
    competitor_ids = list(
        ordered_competitor_ids
    )

    count = len(
        competitor_ids
    )

    if count < 3:

        return {
            "top": [],
            "middle": competitor_ids,
            "bottom": [],
        }

    edge_count = (
        count // 3
    )

    return {
        "top":
            competitor_ids[
                :edge_count
            ],

        "middle":
            competitor_ids[
                edge_count:
                count - edge_count
            ],

        "bottom":
            competitor_ids[
                count - edge_count:
            ],
    }


def calculate_adjustments_from_personal_results(
    personal_results,
):
    """
    Determine the next-race PY changes from PERSONAL
    Handicap finishing positions, not normal HAND results.
    """
    adjustments = {
        competitor_id: 0
        for competitor_id in personal_results[
            "competitor_id"
        ]
    }

    eligible = personal_results[
        personal_results[
            "eligible_for_adjustment"
        ]
    ].copy()

    eligible.sort_values(
        [
            "personal_corrected_position",
            "personal_corrected_time",
        ],
        inplace=True,
        kind="stable",
    )

    groups = split_into_thirds(
        eligible[
            "competitor_id"
        ].tolist()
    )

    for competitor_id in groups[
        "top"
    ]:
        adjustments[
            competitor_id
        ] = -10

    for competitor_id in groups[
        "bottom"
    ]:
        adjustments[
            competitor_id
        ] = 10

    return (
        adjustments,
        groups,
    )


def normalise_competitor_ids(df):
    """
    Return a copy with stable string competitor IDs.

    Blank IDs remain blank and must not become Personal
    Handicap state keys.
    """
    result = df.copy()

    result["competitor_id"] = (
        result["competitor_id"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.removesuffix(".0")
    )

    return result


def initialise_personal_pys(
    race_entries,
):
    """
    Initialise each boat from the normal class PY in its
    first chronological HAND result.
    """
    personal_pys = {}

    for _, row in race_entries.iterrows():

        competitor_id = row[
            "competitor_id"
        ]

        if competitor_id == "":
            continue

        if competitor_id in personal_pys:
            continue

        if pd.isna(
            row.get(
                "py"
            )
        ):
            continue

        personal_pys[
            competitor_id
        ] = float(
            row["py"]
        )

    return personal_pys


def calculate_personal_race(
    normal_race,
    current_personal_pys,
):
    """
    Recalculate one race using the Personal PY state that
    existed before this race.
    """
    result = normal_race.copy()

    result[
        "personal_py_before"
    ] = result[
        "competitor_id"
    ].map(
        current_personal_pys
    )

    result[
        "personal_corrected_time"
    ] = pd.NA

    status_series = result[
        "race_status"
    ].apply(
        normalise_status
    )

    eligible_time_mask = (
        ~status_series.isin(
            EXCLUDED_STATUSES
        )
        &
        result[
            "adjusted_elapsed_time"
        ].notna()
        &
        result[
            "personal_py_before"
        ].notna()
    )

    result.loc[
        eligible_time_mask,
        "personal_corrected_time",
    ] = calculate_corrected_time(
        result.loc[
            eligible_time_mask,
            "adjusted_elapsed_time",
        ].astype(float),
        result.loc[
            eligible_time_mask,
            "personal_py_before",
        ].astype(float),
    )

    result[
        "personal_corrected_time"
    ] = pd.to_numeric(
        result[
            "personal_corrected_time"
        ],
        errors="coerce",
    )

    result[
        "eligible_for_adjustment"
    ] = [
        is_adjustment_eligible(
            status,
            corrected_time,
        )
        for status, corrected_time in zip(
            result[
                "race_status"
            ],
            result[
                "personal_corrected_time"
            ],
        )
    ]

    result[
        "personal_corrected_position"
    ] = pd.NA

    eligible_mask = result[
        "eligible_for_adjustment"
    ]

    result.loc[
        eligible_mask,
        "personal_corrected_position",
    ] = (
        result.loc[
            eligible_mask,
            "personal_corrected_time",
        ]
        .rank(
            method="min",
            ascending=True,
        )
        .astype("Int64")
    )

    return result


def replay_personal_handicap(
    race_files,
):
    """
    Replay all supplied HAND races chronologically.

    Race N:
      1. Uses Personal PY state before Race N.
      2. Calculates Personal Handicap positions.
      3. Uses those Personal positions to assign +/-10.
      4. Carries the changed PY into Race N+1.
    """
    if not race_files:
        raise ValueError(
            "No eligible HAND races supplied."
        )

    first_race = normalise_competitor_ids(
        pd.read_excel(
            race_files[0][2]
        )
    )

    current_personal_pys = (
        initialise_personal_pys(
            first_race
        )
    )

    ledger_frames = []
    race_result_frames = []

    for (
        race_date,
        race_number,
        path,
    ) in race_files:

        normal_race = normalise_competitor_ids(
            pd.read_excel(
                path
            )
        )

        # Boats first appearing later in the season start
        # from their normal class PY in that first race.
        new_pys = initialise_personal_pys(
            normal_race
        )

        for competitor_id, py_value in (
            new_pys.items()
        ):
            current_personal_pys.setdefault(
                competitor_id,
                py_value,
            )

        personal_race = (
            calculate_personal_race(
                normal_race,
                current_personal_pys,
            )
        )

        adjustments, groups = (
            calculate_adjustments_from_personal_results(
                personal_race
            )
        )

        group_by_id = {}

        for competitor_id in groups[
            "top"
        ]:
            group_by_id[
                competitor_id
            ] = "TOP"

        for competitor_id in groups[
            "middle"
        ]:
            group_by_id[
                competitor_id
            ] = "MIDDLE"

        for competitor_id in groups[
            "bottom"
        ]:
            group_by_id[
                competitor_id
            ] = "BOTTOM"

        personal_race[
            "adjustment_group"
        ] = personal_race[
            "competitor_id"
        ].map(
            group_by_id
        ).fillna(
            "EXCLUDED"
        )

        personal_race[
            "py_adjustment"
        ] = personal_race[
            "competitor_id"
        ].map(
            adjustments
        ).fillna(
            0
        ).astype(int)

        personal_race[
            "personal_py_after"
        ] = (
            personal_race[
                "personal_py_before"
            ]
            +
            personal_race[
                "py_adjustment"
            ]
        )

        personal_race[
            "race_date"
        ] = race_date

        personal_race[
            "race_number"
        ] = race_number

        personal_race[
            "source_file"
        ] = path.name

        for _, row in (
            personal_race.iterrows()
        ):

            competitor_id = row[
                "competitor_id"
            ]

            if pd.notna(
                row[
                    "personal_py_after"
                ]
            ):
                current_personal_pys[
                    competitor_id
                ] = float(
                    row[
                        "personal_py_after"
                    ]
                )

        ledger_frames.append(
            personal_race
        )

        race_output = personal_race[
            [
                "competitor_id",
                "boat_type",
                "sail_number",
                "helm",
                "crew",
                "race_status",
                "personal_py_before",
                "personal_corrected_time",
                "personal_corrected_position",
                "adjustment_group",
                "py_adjustment",
                "personal_py_after",
                "race_date",
                "race_number",
                "source_file",
            ]
        ].copy()

        race_result_frames.append(
            race_output
        )

    ledger = pd.concat(
        ledger_frames,
        ignore_index=True,
    )

    results = pd.concat(
        race_result_frames,
        ignore_index=True,
    )

    return (
        results,
        ledger,
        current_personal_pys,
    )


def format_sail_number(value):
    if pd.isna(value):
        return ""

    try:
        numeric = float(value)

        if numeric.is_integer():
            return str(
                int(numeric)
            )

    except (
        TypeError,
        ValueError,
    ):
        pass

    return str(value)


def build_personal_standings(
    results,
    discards,
):
    """
    Build Boat-based series standings from the Personal
    Handicap race positions.

    The output follows the normal series standings layout.
    """
    race_keys = (
        results[
            [
                "race_date",
                "race_number",
                "source_file",
            ]
        ]
        .drop_duplicates()
        .sort_values(
            [
                "race_date",
                "race_number",
            ]
        )
        .reset_index(
            drop=True
        )
    )

    metadata = (
        results[
            [
                "competitor_id",
                "boat_type",
                "sail_number",
                "helm",
                "crew",
            ]
        ]
        .drop_duplicates(
            subset=[
                "competitor_id"
            ],
            keep="first",
        )
        .set_index(
            "competitor_id"
        )
    )

    competitor_ids = (
        results[
            "competitor_id"
        ]
        .dropna()
        .astype(str)
        .drop_duplicates()
        .tolist()
    )

    fleet_size = len(
        competitor_ids
    )

    dnc_score = (
        fleet_size + 1
    )

    numeric_scores = pd.DataFrame(
        index=competitor_ids
    )

    status_table = pd.DataFrame(
        index=competitor_ids
    )

    race_labels = []

    for race_index, race_info in (
        race_keys.iterrows()
    ):

        race_date = pd.to_datetime(
            race_info[
                "race_date"
            ]
        )

        race_number = int(
            race_info[
                "race_number"
            ]
        )

        source_file = race_info[
            "source_file"
        ]

        label = (
            f"Race{race_number} "
            f"({race_date.strftime('%d %b')})"
        )

        race_labels.append(
            label
        )

        race = results[
            results[
                "source_file"
            ] == source_file
        ].copy()

        race[
            "competitor_id"
        ] = (
            race[
                "competitor_id"
            ]
            .astype(str)
        )

        race_entry_count = len(
            race
        )

        race_penalty = (
            race_entry_count + 1
        )

        score_by_id = {}

        status_by_id = {}

        for _, row in race.iterrows():

            competitor_id = row[
                "competitor_id"
            ]

            status = normalise_status(
                row.get(
                    "race_status",
                    "",
                )
            )

            position = row.get(
                "personal_corrected_position"
            )

            if status in EXCLUDED_STATUSES:
                score = race_penalty
            elif pd.notna(position):
                score = int(
                    position
                )
            else:
                score = race_penalty

            score_by_id[
                competitor_id
            ] = score

            status_by_id[
                competitor_id
            ] = status

        numeric_scores[
            label
        ] = [
            score_by_id.get(
                competitor_id,
                dnc_score,
            )
            for competitor_id in competitor_ids
        ]

        status_table[
            label
        ] = [
            status_by_id.get(
                competitor_id,
                "DNC",
            )
            for competitor_id in competitor_ids
        ]

    score_table = pd.DataFrame(
        {
            "competitor_id":
                competitor_ids,
        }
    )

    score_table[
        "Boat"
    ] = score_table[
        "competitor_id"
    ].map(
        metadata[
            "boat_type"
        ]
    )

    score_table[
        "Sail Number"
    ] = (
        score_table[
            "competitor_id"
        ]
        .map(
            metadata[
                "sail_number"
            ]
        )
        .apply(
            format_sail_number
        )
    )

    score_table[
        "Helm"
    ] = score_table[
        "competitor_id"
    ].map(
        metadata[
            "helm"
        ]
    )

    score_table[
        "Crew"
    ] = (
        score_table[
            "competitor_id"
        ]
        .map(
            metadata[
                "crew"
            ]
        )
        .fillna("")
    )

    for competitor_id in competitor_ids:

        row_scores = numeric_scores.loc[
            competitor_id
        ].tolist()

        discard_indices = (
            get_discard_indices(
                row_scores,
                discards,
            )
        )

        row_index = score_table.index[
            score_table[
                "competitor_id"
            ] == competitor_id
        ][0]

        for race_index, label in enumerate(
            race_labels
        ):

            score = int(
                numeric_scores.loc[
                    competitor_id,
                    label,
                ]
            )

            status = str(
                status_table.loc[
                    competitor_id,
                    label,
                ]
            ).upper()

            if status == "DNC":
                text = (
                    f"{score} DNC"
                )

            elif status in [
                "RET",
                "DNF",
                "DNS",
                "DSQ",
            ]:
                text = (
                    f"{score} {status}"
                )

            else:
                text = str(
                    score
                )

            if race_index in discard_indices:
                text = (
                    f"({text})"
                )

            if score == 1:
                text = (
                    f'<span class="gold">'
                    f'{text}</span>'
                )

            elif score == 2:
                text = (
                    f'<span class="silver">'
                    f'{text}</span>'
                )

            elif score == 3:
                text = (
                    f'<span class="bronze">'
                    f'{text}</span>'
                )

            score_table.loc[
                row_index,
                label,
            ] = text

    score_table[
        "Total Score"
    ] = numeric_scores.sum(
        axis=1
    ).values

    score_table[
        "Net Score"
    ] = numeric_scores.apply(
        lambda row:
            calculate_series_net_score(
                row.tolist(),
                discards,
            ),
        axis=1,
    ).values

    score_table[
        "_tiebreak_key"
    ] = numeric_scores.apply(
        lambda row:
            build_tiebreak_key(
                row.tolist(),
                discards,
            ),
        axis=1,
    ).values

    score_table = (
        score_table
        .sort_values(
            by=[
                "Net Score",
                "_tiebreak_key",
            ],
            ascending=[
                True,
                True,
            ],
            kind="stable",
        )
        .reset_index(
            drop=True
        )
    )

    score_table.drop(
        columns=[
            "_tiebreak_key"
        ],
        inplace=True,
    )

    score_table.insert(
        0,
        "Pos.",
        range(
            1,
            len(score_table) + 1
        )
    )

    return (
        score_table,
        fleet_size,
        dnc_score,
        race_labels,
    )


def build_current_py_table(
    ledger,
    current_personal_pys,
):
    """
    Build a compact starting/current PY summary.
    """
    metadata = (
        ledger[
            [
                "competitor_id",
                "boat_type",
                "sail_number",
                "helm",
                "crew",
            ]
        ]
        .drop_duplicates(
            subset=[
                "competitor_id"
            ],
            keep="first",
        )
        .set_index(
            "competitor_id"
        )
    )

    starting_py = (
        ledger
        .sort_values(
            [
                "race_date",
                "race_number",
            ]
        )
        .drop_duplicates(
            subset=[
                "competitor_id"
            ],
            keep="first",
        )
        .set_index(
            "competitor_id"
        )[
            "personal_py_before"
        ]
    )

    rows = []

    for competitor_id, current_py in sorted(
        current_personal_pys.items(),
        key=lambda item: str(
            item[0]
        ),
    ):

        if competitor_id not in metadata.index:
            continue

        start_py = starting_py.get(
            competitor_id
        )

        rows.append(
            {
                "Boat":
                    metadata.loc[
                        competitor_id,
                        "boat_type",
                    ],

                "Sail Number":
                    format_sail_number(
                        metadata.loc[
                            competitor_id,
                            "sail_number",
                        ]
                    ),

                "Helm":
                    metadata.loc[
                        competitor_id,
                        "helm",
                    ],

                "Starting PY":
                    int(
                        round(
                            float(
                                start_py
                            )
                        )
                    ),

                "Current Personal PY":
                    int(
                        round(
                            float(
                                current_py
                            )
                        )
                    ),

                "Change":
                    int(
                        round(
                            float(
                                current_py
                                -
                                start_py
                            )
                        )
                    ),
            }
        )

    current_table = pd.DataFrame(
        rows
    )

    if not current_table.empty:

        current_table.sort_values(
            [
                "Boat",
                "Sail Number",
            ],
            inplace=True,
            kind="stable",
        )

        current_table.reset_index(
            drop=True,
            inplace=True,
        )

    return current_table


def write_outputs(
    results,
    ledger,
    current_personal_pys,
    output_path,
    series_name,
    discards,
):
    output_path = Path(
        output_path
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    (
        standings,
        fleet_size,
        dnc_score,
        race_labels,
    ) = build_personal_standings(
        results,
        discards,
    )

    current_table = (
        build_current_py_table(
            ledger,
            current_personal_pys,
        )
    )

    with pd.ExcelWriter(
        output_path,
        engine="openpyxl",
    ) as writer:

        standings.to_excel(
            writer,
            sheet_name="Standings",
            index=False,
        )

        ledger.to_excel(
            writer,
            sheet_name="Handicap History",
            index=False,
        )

        current_table.to_excel(
            writer,
            sheet_name="Current Personal PY",
            index=False,
        )

    html_path = output_path.with_suffix(
        ".html"
    )

    public_standings = standings.drop(
        columns=[
            "competitor_id"
        ]
    )

    standings_html = (
        public_standings
        .to_html(
            index=False,
            escape=False,
        )
    )

    current_html = (
        current_table
        .to_html(
            index=False,
            escape=False,
        )
    )

    logo_file = Path(
        "img/club_logo.jpg"
    )

    logo_html = ""

    if logo_file.exists():

        logo_data = (
            base64.b64encode(
                logo_file.read_bytes()
            )
            .decode("ascii")
        )

        logo_html = (
            f'<img '
            f'class="club-logo" '
            f'src="data:image/jpeg;base64,{logo_data}" '
            f'alt="Club Logo">'
        )

    html = f"""
    <html>

    <head>

    <title>{series_name}</title>

    <style>

    body {{
        font-family: Arial, sans-serif;
        margin: 30px;
    }}

    .page-header {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
    }}

    .club-logo {{
        width: 120px;
        height: auto;
    }}

    table {{
        border-collapse: collapse;
        margin-bottom: 30px;
    }}

    th, td {{
        border: 1px solid #cccccc;
        padding: 6px;
    }}

    th {{
        background: #003366;
        color: white;
    }}

    .gold {{
        display: block;
        background-color: #FFD700;
        font-weight: bold;
        text-align: center;
        margin: -6px;
        padding: 6px;
    }}

    .silver {{
        display: block;
        background-color: #C0C0C0;
        font-weight: bold;
        text-align: center;
        margin: -6px;
        padding: 6px;
    }}

    .bronze {{
        display: block;
        background-color: #CD7F32;
        font-weight: bold;
        text-align: center;
        margin: -6px;
        padding: 6px;
    }}

    tr:nth-child(even) {{
        background: #f5f5f5;
    }}

    .explanation {{
        margin-top: 6px;
        color: #333333;
    }}

    </style>

    </head>

    <body>

    <div class="page-header">

        <div>

            <h1>{series_name}</h1>

            <p>

            Race type: Personal Handicap<br>
            Scores combined on: Boat<br>
            Races: {len(race_labels)}<br>
            Discards: {discards}<br>
            Entries: {fleet_size}<br>
            DNC score: {dnc_score}

            </p>

            <p class="explanation">

            Top third: PY -10 |
            Middle third: no change |
            Bottom third: PY +10<br>

            DNC, DNS, DNF and RET:
            no Personal PY adjustment

            </p>

        </div>

        {logo_html}

    </div>

    {standings_html}

    <h2>Current Personal PY</h2>

    {current_html}

    </body>

    </html>
    """

    with open(
        html_path,
        "w",
        encoding="utf-8",
    ) as handle:

        handle.write(
            html
        )

    print(
        f"Saved Personal Handicap Excel: "
        f"{output_path}"
    )

    print(
        f"Saved Personal Handicap HTML: "
        f"{html_path}"
    )

    webbrowser.open(
        html_path.resolve().as_uri()
    )

    return (
        standings,
        current_table,
        html_path,
    )


def compile_personal_handicap(
    start_date,
    end_date,
    results_dir="results",
    output_path=None,
    sundays_only=True,
):
    race_files = discover_handicap_races(
        results_dir,
        start_date,
        end_date,
        sundays_only=sundays_only,
    )

    if not race_files:
        raise ValueError(
            "No eligible HAND races found "
            "in the selected date range."
        )

    print(
        f"Found {len(race_files)} eligible "
        f"HAND races:"
    )

    for _, _, path in race_files:
        print(
            f"  {path.name}"
        )

    results, ledger, current_pys = (
        replay_personal_handicap(
            race_files
        )
    )

    if output_path is None:

        start_code = start_date.strftime(
            "%d%m%Y"
        )

        end_code = end_date.strftime(
            "%d%m%Y"
        )

        output_path = (
            Path("results/Series")
            /
            (
                "Personal_Handicap_"
                f"{start_code}_to_{end_code}.xlsx"
            )
        )

    standard_discards = get_discard_count(
        len(race_files)
    )

    series_name = (
        Path(output_path)
        .stem
        .replace(
            "_",
            " "
        )
    )

    write_outputs(
        results,
        ledger,
        current_pys,
        output_path,
        series_name,
        standard_discards,
    )

    print(
        f"\nSaved Personal Handicap: "
        f"{output_path}"
    )

    return (
        results,
        ledger,
        current_pys,
    )


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=(
            "Compile a progressive Personal Handicap "
            "from archived HAND result workbooks."
        )
    )

    parser.add_argument(
        "--start-date",
        help="Start date in DD/MM/YYYY format.",
    )

    parser.add_argument(
        "--end-date",
        help="End date in DD/MM/YYYY format.",
    )

    parser.add_argument(
        "--results-dir",
        default="results",
    )

    parser.add_argument(
        "--output",
        default=None,
    )

    parser.add_argument(
        "--include-other-days",
        action="store_true",
        help=(
            "Include HAND races on days other than Sunday."
        ),
    )

    args = parser.parse_args()

    start_text = (
        args.start_date
        or input(
            "Start date (DD/MM/YYYY): "
        ).strip()
    )

    end_text = (
        args.end_date
        or input(
            "End date (DD/MM/YYYY): "
        ).strip()
    )

    start_date = datetime.strptime(
        start_text,
        "%d/%m/%Y",
    ).date()

    end_date = datetime.strptime(
        end_text,
        "%d/%m/%Y",
    ).date()

    if end_date < start_date:
        raise ValueError(
            "End date cannot be before start date."
        )

    compile_personal_handicap(
        start_date=start_date,
        end_date=end_date,
        results_dir=args.results_dir,
        output_path=args.output,
        sundays_only=not args.include_other_days,
    )
