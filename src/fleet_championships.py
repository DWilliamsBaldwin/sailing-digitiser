#!/usr/bin/env python3

"""
WFSC Fleet and Championship Series.

Configuration-driven championship compilation.

Stage 1:
    - Load championship configuration.
    - Validate discard profiles.
    - Evaluate Sailwave Method A discards.

Existing series-scoring code is not modified.
"""

import json
from pathlib import Path
import pandas as pd

from series_compiler import (
    get_discard_indices,
    calculate_series_net_score,
    build_tiebreak_key,
)

from personal_handicap import (
    replay_personal_handicap,
    build_personal_standings,
)

DEFAULT_CONFIG = Path(
    "config/championships.json"
)

MULTI_BOAT_HELMS_CSV = Path(
    "data/reference/multi_boat_helms.csv"
)


def load_multi_boat_helms(
    csv_path=MULTI_BOAT_HELMS_CSV,
):
    """
    Map CompetitorIDs to a stable helm identity.

    All IDs belonging to the same helm resolve
    to the first CompetitorID in that CSV row.
    """
    df = pd.read_csv(
        csv_path,
        dtype=str,
    ).fillna("")

    required = {
        "Name",
        "CompetitorID1",
        "CompetitorID2",
        "CompetitorID3",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Missing multi-boat columns: {sorted(missing)}"
        )

    lookup = {}

    for _, row in df.iterrows():
        primary_id = row["CompetitorID1"].strip()

        if not primary_id:
            raise ValueError(
                "Multi-boat helm has no primary CompetitorID"
            )

        for column in (
            "CompetitorID1",
            "CompetitorID2",
            "CompetitorID3",
        ):
            competitor_id = row[column].strip()

            if not competitor_id:
                continue

            if competitor_id in lookup:
                raise ValueError(
                    f"Duplicate multi-boat ID: {competitor_id}"
                )

            lookup[competitor_id] = primary_id

    return lookup

def load_wednesday_fleet_membership(
    sailors_csv="data/reference/sailors.csv",
    multi_boat_lookup=None,
):
    """
    Load Wednesday Gold, Silver and Bronze membership.

    Membership follows the helm across multiple boats.
    Conflicting classifications raise an error.
    """
    if multi_boat_lookup is None:
        multi_boat_lookup = load_multi_boat_helms()

    df = pd.read_csv(
        sailors_csv,
        dtype=str,
    ).fillna("")

    df.columns = df.columns.str.strip()

    required = {
        "CompetitorID",
        "Wed Fleet",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Missing Wednesday fleet columns: {sorted(missing)}"
        )

    fleet_codes = {
        "G": "gold",
        "S": "silver",
        "B": "bronze",
    }

    helm_fleets = {}
    competitor_fleets = {}

    for _, row in df.iterrows():

        competitor_id = str(
            row["CompetitorID"]
        ).strip()

        fleet_code = str(
            row["Wed Fleet"]
        ).strip().upper()

        if not competitor_id:
            raise ValueError(
                "Blank CompetitorID in sailors.csv"
            )

        if fleet_code not in fleet_codes:
            raise ValueError(
                f"Invalid Wednesday Fleet '{fleet_code}' "
                f"for {competitor_id}"
            )

        helm_id = multi_boat_lookup.get(
            competitor_id,
            competitor_id,
        )

        fleet_name = fleet_codes[fleet_code]

        if helm_id in helm_fleets:

            if helm_fleets[helm_id] != fleet_name:
                raise ValueError(
                    f"Conflicting Wednesday fleets for "
                    f"helm {helm_id}: "
                    f"{helm_fleets[helm_id]} and {fleet_name}"
                )

        else:
            helm_fleets[helm_id] = fleet_name

        competitor_fleets[competitor_id] = fleet_name

    return competitor_fleets

def load_championship_config(
    config_path=DEFAULT_CONFIG,
):
    path = Path(config_path)

    with path.open(
        "r",
        encoding="utf-8",
    ) as handle:
        config = json.load(handle)

    if config.get("schema_version") != 1:
        raise ValueError(
            "Unsupported championship configuration version."
        )

    if config.get("scoring_mode") not in [
        "boat",
        "helm",
    ]:
        raise ValueError(
            "Invalid championship scoring mode."
        )

    for name, profile in config[
        "discard_profiles"
    ].items():

        validate_discard_profile(
            name,
            profile,
        )

    return config


def validate_discard_profile(
    name,
    profile,
):
    if profile.get("type") == "formula":

        if profile.get("rule") != "floor_one_third":
            raise ValueError(
                f"Unknown discard formula in {name}"
            )

        return

    if profile.get("type") != "sailwave_profile":
        raise ValueError(
            f"Unsupported discard profile: {name}"
        )

    values = profile.get(
        "values"
    )

    if not isinstance(values, list) or not values:
        raise ValueError(
            f"Empty discard profile: {name}"
        )

    previous = 0

    for race_count, value in enumerate(
        values,
        start=1,
    ):

        if type(value) is not int:
            raise ValueError(
                f"Non-integer discard value in {name}"
            )

        if value < 0:
            raise ValueError(
                f"Negative discard value in {name}"
            )

        if value > race_count:
            raise ValueError(
                f"Too many discards in {name}"
            )

        if value < previous:
            raise ValueError(
                f"Discard profile decreases in {name}"
            )

        previous = value


def calculate_discards(
    races_sailed,
    profile,
):
    """
    Calculate discards using a configurable rule.

    Supported:
      - formula: floor_one_third
      - sailwave_profile: explicit lookup table
    """
    if races_sailed <= 0:
        return 0

    profile_type = profile.get("type")

    if profile_type == "formula":

        rule = profile.get("rule")

        if rule == "floor_one_third":

            if races_sailed < 3:
                return 0

            return (races_sailed + 1) // 3

        raise ValueError(
            f"Unknown discard formula: {rule}"
        )

    if profile_type == "sailwave_profile":

        values = profile["values"]

        index = min(
            races_sailed - 1,
            len(values) - 1,
        )

        return values[index]

    raise ValueError(
        f"Unknown discard profile type: {profile_type}"
    )

def discover_championship_races(
    results_dir,
    start_date,
    end_date,
    race_type,
    sundays_only=True,
    wednesdays_only=False,
):
    """
    Discover archived race results within a date range.

    Sort chronologically, then by numeric race number.
    """
    from datetime import datetime

    results_dir = Path(results_dir)

    found = []

    for path in results_dir.glob(
        f"Race*_{race_type}_*_results.xlsx"
    ):

        parts = path.stem.split("_")

        if len(parts) < 4:
            continue

        race_name = parts[0]
        date_text = parts[2]

        if not race_name.startswith("Race"):
            continue

        race_number_text = race_name[4:]

        if not race_number_text.isdigit():
            continue

        try:
            race_date = datetime.strptime(
                date_text,
                "%d%m%Y",
            ).date()

        except ValueError:
            continue

        if not (
            start_date <= race_date <= end_date
        ):
            continue

        if (
            sundays_only
            and race_date.weekday() != 6
        ):
            continue

        if (
            wednesdays_only
            and race_date.weekday() != 2
        ):
            continue

        found.append(
            (
                race_date,
                int(race_number_text),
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

def print_championship_inventory(
    config,
    results_dir,
):
    """
    Print discovered Handicap/Pursuit race counts
    for Overall, Spring and Autumn.
    """
    from datetime import date

    for period_name, period in config[
        "periods"
    ].items():

        start_date = date.fromisoformat(
            period["start"]
        )

        end_date = date.fromisoformat(
            period["end"]
        )

        print(
            f"\n{period_name.upper()}"
        )

        for race_type in [
            "HAND",
            "PURS",
        ]:

            races = discover_championship_races(
                results_dir,
                start_date,
                end_date,
                race_type,
                sundays_only=config.get(
                    "sundays_only",
                    True,
                ),
            )

            print(
                f"  {race_type}: "
                f"{len(races)} races"
            )

def load_championship_eligibility(
    sailors_csv,
    config,
):
    """
    Load explicit Women's and Junior eligibility.

    Eligibility is associated with the helm, not
    inferred from names or boat classes.
    """
    import pandas as pd

    df = pd.read_csv(
        sailors_csv,
        dtype=str,
    )

    required = [
        "CompetitorID",
        "Helm Name",
        config["eligibility_columns"]["women"],
        config["eligibility_columns"]["junior"],
    ]

    missing = [
        col
        for col in required
        if col not in df.columns
    ]

    if missing:
        raise ValueError(
            f"Missing eligibility columns: {missing}"
        )

    multi_boat_lookup = load_multi_boat_helms()

    df["helm_key"] = df.apply(
        lambda row: multi_boat_lookup.get(
            str(row["CompetitorID"]).strip(),
            " ".join(
                str(row["Helm Name"]).strip().split()
            ).casefold(),
        ),
        axis=1,
    )

    for category in [
        "women",
        "junior",
    ]:

        source_col = (
            config["eligibility_columns"][category]
        )

        df[
            f"{category}_eligible"
        ] = (
            df[source_col]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
            .eq("Y")
        )

    return df

def classify_fleet(
    boat_type,
    config,
):
    """
    Return the championship fleet for a boat.

    Any class not explicitly assigned to one of
    the six named fleets enters Menagerie.
    """
    boat_type = str(
        boat_type
    ).strip().upper()

    for fleet_name, classes in config[
        "fleets"
    ].items():

        normalised_classes = [
            str(value).strip().upper()
            for value in classes
        ]

        if boat_type in normalised_classes:
            return fleet_name

    return "menagerie"

def calculate_fleet_positions(
    race_df,
    config,
):
    """
    Calculate finishing positions within each fleet.

    The original corrected_position is preserved.
    """
    import pandas as pd

    result = race_df.copy()

    result["fleet"] = (
        result["boat_type"]
        .apply(
            lambda value:
                classify_fleet(
                    value,
                    config,
                )
        )
    )

    result["fleet_position"] = pd.NA

    for fleet_name, group in result.groupby(
        "fleet"
    ):

        valid = group[
            ~group["race_status"]
            .fillna("")
            .astype(str)
            .str.upper()
            .isin([
                "DNF",
                "DNS",
                "RET",
                "DSQ",
            ])
        ].copy()

        valid.sort_values(
            "corrected_position",
            inplace=True,
        )

        positions = pd.Series(
            range(
                1,
                len(valid) + 1,
            ),
            index=valid.index,
        )

        result.loc[
            valid.index,
            "fleet_position",
        ] = positions

    return result

def calculate_wednesday_fleet_positions(
    race_df,
    competitor_fleets,
):
    """
    Calculate finishing positions separately
    within Wednesday Gold, Silver and Bronze.

    Original corrected_position is preserved.
    """
    result = race_df.copy()

    result["wednesday_fleet"] = (
        result["competitor_id"]
        .fillna("")
        .astype(str)
        .str.strip()
        .map(competitor_fleets)
    )

    missing = result[
        result["wednesday_fleet"].isna()
    ]

    if not missing.empty:
        raise ValueError(
            "Wednesday fleet classification missing for: "
            f"{missing['competitor_id'].tolist()}"
        )

    result["fleet_position"] = pd.NA

    for fleet_name, group in result.groupby(
        "wednesday_fleet"
    ):

        valid = group[
            ~group["race_status"]
            .fillna("")
            .astype(str)
            .str.upper()
            .isin([
                "DNC",
                "DNF",
                "DNS",
                "RET",
                "DSQ",
            ])
        ].copy()

        valid.sort_values(
            "corrected_position",
            inplace=True,
        )

        positions = pd.Series(
            range(1, len(valid) + 1),
            index=valid.index,
        )

        result.loc[
            valid.index,
            "fleet_position",
        ] = positions

    return result

def get_championship_identity(
    row,
    championship,
    config,
    multi_boat_lookup=None,
    scoring_mode_override=None,
):
    """
    Return the identity used to combine race results
    within a championship.
    """
    championship = str(
        championship
    ).strip().lower()

    helm_based = {
        "laser",
        "women",
        "junior",
    }

    if scoring_mode_override is not None:
        mode = scoring_mode_override
    elif championship == "personal_handicap":
        mode = "boat"
    elif championship in helm_based:
        mode = "helm"
    else:
        mode = config["scoring_mode"]

    competitor_id = str(
        row["competitor_id"]
    ).strip()

    if mode == "boat":
        return competitor_id

    if multi_boat_lookup:
        mapped_id = multi_boat_lookup.get(
            competitor_id
        )

        if mapped_id:
            return mapped_id

    helm = str(
        row["helm"]
    ).strip()

    return " ".join(
        helm.split()
    ).casefold()

def count_starting_area_boats(fleet):
    """
    Count boats that came to the starting area.

    DNC is excluded.
    DNS, DNF, RET, DSQ and finishers are included.
    """
    if fleet.empty:
        return 0

    statuses = (
        fleet["race_status"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    return int(
        (~statuses.eq("DNC")).sum()
    )


def fleet_race_has_starters(fleet):
    """
    A fleet race qualifies when at least one boat
    came to the starting area.
    """
    return count_starting_area_boats(fleet) > 0

def calculate_championship_penalties(
    series_fleet_size,
    race_starting_area_count,
    scoring_rule="A5.3",
):
    """
    Calculate championship non-finisher penalties.

    A5.2:
        All non-finishers receive series fleet + 1.

    A5.3:
        DNC receives series fleet + 1.
        DNS/DNF/RET/DSQ receive starting-area count + 1.
    """
    if scoring_rule not in ("A5.2", "A5.3"):
        raise ValueError(
            f"Unsupported scoring rule: {scoring_rule}"
        )

    dnc_score = series_fleet_size + 1

    if scoring_rule == "A5.2":
        other_score = dnc_score
    else:
        other_score = race_starting_area_count + 1

    return {
        "DNC": dnc_score,
        "DNS": other_score,
        "DNF": other_score,
        "RET": other_score,
        "DSQ": other_score,
    }

def calculate_category_positions(
    selected_entries,
):
    """
    Calculate race positions within an eligibility category.

    Preserve the original corrected_position.
    Exclude non-finishers from normal finishing positions.
    """
    result = selected_entries.copy()

    result["category_position"] = pd.NA

    statuses = (
        result["race_status"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    finishers = result[
        ~statuses.isin(
            ["DNC", "DNS", "DNF", "RET", "DSQ"]
        )
    ].copy()

    finishers.sort_values(
        "corrected_position",
        inplace=True,
        kind="stable",
    )

    result.loc[
        finishers.index,
        "category_position",
    ] = range(
        1,
        len(finishers) + 1,
    )

    return result

def select_eligible_championship_entries(
    race_df,
    championship,
    eligibility_df,
):
    """
    Select Women's or Junior championship entries.

    Eligibility follows the helm across different boats.
    The source race dataframe is not modified.
    """
    championship = str(
        championship
    ).strip().lower()

    if championship not in (
        "women",
        "junior",
    ):
        raise ValueError(
            f"Unsupported eligibility championship: "
            f"{championship}"
        )

    eligibility_column = (
        f"{championship}_eligible"
    )

    eligible_helms = set(
        eligibility_df.loc[
            eligibility_df[
                eligibility_column
            ],
            "helm_key",
        ]
    )

    result = race_df.copy()

    multi_boat_lookup = load_multi_boat_helms()

    result["helm_key"] = result.apply(
        lambda row: multi_boat_lookup.get(
            str(row["competitor_id"]).strip(),
            " ".join(
                str(row["helm"]).strip().split()
            ).casefold(),
        ),
        axis=1,
    )

    return result[
        result[
            "helm_key"
        ].isin(
            eligible_helms
        )
    ].copy()

def validate_championship_standings(
    standings,
    fleet_name,
    config,
    scoring_mode_override=None,
):
    """
    Ensure championship identities are unique.
    Boat-based championships may contain
    multiple entries for the same helm.
    """

    helm_based = {
        "laser",
        "women",
        "junior",
    }

    if scoring_mode_override is not None:
        mode = scoring_mode_override
    elif fleet_name == "personal_handicap":
        mode = "boat"
    elif fleet_name in helm_based:
        mode = "helm"
    else:
        mode = config["scoring_mode"]

    if mode != "helm":
        return

    duplicates = standings[
        standings["identity"].duplicated(
            keep=False
        )
    ]

    if not duplicates.empty:
        raise ValueError(
            f"Duplicate helm identities in "
            f"{fleet_name} championship:\n"
            f"{duplicates[['identity', 'Helm']]}"
        )

def build_fleet_championship_standings(
    race_files,
    fleet_name,
    config,
    discard_profile="standard",
    eligibility_df=None,
    wednesday_fleets=None,
    scoring_mode_override=None,
    multi_boat_lookup=None,
):
    """
    Build one fleet championship from archived race results.

    Race positions are recalculated within the fleet.
    Races without fleet participation are excluded.
    """

    race_data = []
    metadata = {}

    if multi_boat_lookup is None:
        multi_boat_lookup = load_multi_boat_helms()

    for race_date, race_number, path in race_files:

        df = pd.read_excel(path)

        if fleet_name in ("gold", "silver", "bronze"):

            if wednesday_fleets is None:
                raise ValueError(
                    "Wednesday fleet membership required"
                )

            df = calculate_wednesday_fleet_positions(
                df,
                wednesday_fleets,
            )

            fleet = df[
                df["wednesday_fleet"] == fleet_name
            ].copy()

        elif fleet_name in ("women", "junior"):
            if eligibility_df is None:
                raise ValueError("Eligibility reference required")
            fleet = select_eligible_championship_entries(df, fleet_name, eligibility_df)
            fleet = calculate_category_positions(fleet)
        elif fleet_name == "all":
            fleet = df.copy()
        else:
            df = calculate_fleet_positions(df, config)
            fleet = df[df["fleet"] == fleet_name].copy()

        if not fleet_race_has_starters(
            fleet
        ):
            continue

        label = (
            f"Race{race_number} "
            f"({race_date.strftime('%d %b')})"
        )

        race_data.append(
            (label, fleet)
        )

        for _, row in fleet.iterrows():

            identity = get_championship_identity(
                row,
                fleet_name,
                config,
                multi_boat_lookup,
                scoring_mode_override,
            )

            if identity not in metadata:

                metadata[identity] = {
                    "Boat": row["boat_type"],
                    "Sail Number": row["sail_number"],
                    "Helm": row["helm"],
                    "Crew": row["crew"],
                }

    if not race_data:
        raise ValueError(
            f"No qualifying races for {fleet_name}"
        )

    identities = list(metadata)

    fleet_size = len(identities)
    dnc_score = fleet_size + 1

    race_count = len(race_data)

    profile = config[
        "discard_profiles"
    ][discard_profile]

    discards = calculate_discards(
        race_count,
        profile,
    )

    rows = []

    for identity in identities:

        scores = []
        statuses = []

        for label, fleet in race_data:

            matching = fleet[
                fleet.apply(
                    lambda row:
                        get_championship_identity(
                            row,
                            fleet_name,
                            config,
                            multi_boat_lookup,
                            scoring_mode_override,
                        ) == identity,
                    axis=1,
                )
            ]

            if matching.empty:

                scores.append(dnc_score)
                statuses.append("DNC")
                continue

            if len(matching) > 1:
                raise ValueError(
                    f"Multiple entries for helm {identity} "
                    f"in {label} ({fleet_name} championship). "
                    "Check the race results and multi-boat mapping."
                )

            row = matching.iloc[0]

            status = str(
                row.get("race_status", "")
            ).strip().upper()

            penalties = calculate_championship_penalties(
                fleet_size,
                count_starting_area_boats(fleet),
                config["scoring_rules"]["appendix_a5"],
            )

            if status in (
                "DNF",
                "DNS",
                "RET",
                "DSQ",
            ):
                score = penalties[status]

            else:

                score = int(
                    row["category_position" if fleet_name in ("women", "junior") else ("corrected_position" if fleet_name == "all" else "fleet_position")]
                )

            scores.append(score)
            statuses.append(status)

        discarded = set(
            get_discard_indices(
                scores,
                discards,
            )
        )

        result = {
            "identity": identity,
            **metadata[identity],
        }

        for index, (label, _) in enumerate(
            race_data
        ):

            score = scores[index]
            status = statuses[index]

            if status in ("DNC", "DNF", "DNS", "RET", "DSQ"):
                text = f"{score} {status}"
            else:
                text = str(score)

            if index in discarded:
                text = f"({text})"

            result[label] = text

        result["Total Score"] = sum(scores)

        result["Net Score"] = (
            calculate_series_net_score(
                scores,
                discards,
            )
        )

        result["_tiebreak"] = (
            build_tiebreak_key(
                scores,
                discards,
            )
        )

        rows.append(result)

    standings = pd.DataFrame(rows)

    standings.sort_values(
        ["Net Score", "_tiebreak"],
        kind="stable",
        inplace=True,
    )

    standings.reset_index(
        drop=True,
        inplace=True,
    )

    standings.drop(
        columns=["_tiebreak"],
        inplace=True,
    )

    standings.insert(
        0,
        "Pos.",
        range(1, len(standings) + 1),
    )

    validate_championship_standings(
        standings,
        fleet_name,
        config,
        scoring_mode_override,
    )

    return standings, {
        "fleet": fleet_name,
        "races": race_count,
        "entries": fleet_size,
        "dnc_score": dnc_score,
        "discards": discards,
    }

def compile_period_championships(
    period_name,
    config,
    results_dir,
    eligibility_df,
):
    """
    Compile the nine Pursuit-derived championships
    for one configured period.

    Returns results in memory only.
    """
    from datetime import date

    period = config["periods"][period_name]

    start_date = date.fromisoformat(
        period["start"]
    )

    end_date = date.fromisoformat(
        period["end"]
    )

    races = discover_championship_races(
        results_dir,
        start_date,
        end_date,
        "PURS",
        sundays_only=config.get(
            "sundays_only",
            True,
        ),
    )

    championships = [
        "women",
        "junior",
        "albacore",
        "comet",
        "enterprise",
        "gp14",
        "laser",
        "menagerie",
        "supernova",
    ]

    compiled = {}

    for championship in championships:

        standings, summary = (
            build_fleet_championship_standings(
                races,
                championship,
                config,
                discard_profile=period[
                    "discard_profile"
                ],
                eligibility_df=eligibility_df,
            )
        )

        compiled[championship] = {
            "standings": standings,
            "summary": summary,
        }

    for race_type, championship_name in (
        ("PURS", "pursuit"),
        ("HAND", "handicap"),
    ):

        all_races = discover_championship_races(
            results_dir,
            start_date,
            end_date,
            race_type,
            sundays_only=config.get(
                "sundays_only",
                True,
            ),
        )

        standings, summary = (
            build_fleet_championship_standings(
                all_races,
                "all",
                config,
                discard_profile=period[
                    "discard_profile"
                ],
            )
        )

        compiled[championship_name] = {
            "standings": standings,
            "summary": summary,
        }

    return compiled

def compile_overall_personal_handicap(
    config,
    results_dir,
):
    """
    Compile Overall Personal Handicap in memory.

    Reuses the existing chronological replay engine.
    No files are written.
    """
    from datetime import date

    period = config["periods"]["overall"]

    start_date = date.fromisoformat(
        period["start"]
    )

    end_date = date.fromisoformat(
        period["end"]
    )

    race_files = discover_championship_races(
        results_dir,
        start_date,
        end_date,
        "HAND",
        sundays_only=config.get(
            "sundays_only",
            True,
        ),
    )

    if not race_files:
        raise ValueError(
            "No Overall HAND races available "
            "for Personal Handicap."
        )

    results, ledger, current_pys = (
        replay_personal_handicap(
            race_files
        )
    )

    profile_name = period["discard_profile"]

    discards = calculate_discards(
        len(race_files),
        config["discard_profiles"][
            profile_name
        ],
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

    summary = {
        "fleet": "personal_handicap",
        "races": len(race_files),
        "entries": fleet_size,
        "dnc_score": dnc_score,
        "discards": discards,
    }

    return {
        "standings": standings,
        "summary": summary,
        "ledger": ledger,
        "current_pys": current_pys,
    }

def compile_special_competitions(
    config,
    results_dir,
):
    """
    Compile configured Winter, Penguins and Trophy Day
    competitions in memory.

    Does not write or modify any files.
    """
    from datetime import date

    compiled = {}

    specials = config.get(
        "special_competitions",
        {},
    )

    for key, competition in specials.items():

        title = competition.get(
            "title",
            key,
        )

        race_type = competition.get(
            "race_type",
        )

        if race_type not in ("HAND", "PURS"):
            raise ValueError(
                f"Invalid race type for {title}"
            )

        profile_name = competition.get(
            "discard_profile",
        )

        if profile_name not in config["discard_profiles"]:
            raise ValueError(
                f"Unknown discard profile for {title}"
            )

        dates = competition.get("dates")

        if dates is not None:

            if not dates:

                compiled[key] = {
                    "title": title,
                    "status": "not_configured",
                }

                continue

            selected_dates = {
                date.fromisoformat(value)
                for value in dates
            }

            start_date = min(selected_dates)
            end_date = max(selected_dates)

        else:

            start_text = competition.get("start")
            end_text = competition.get("end")

            if not start_text or not end_text:

                compiled[key] = {
                    "title": title,
                    "status": "not_configured",
                }

                continue

            start_date = date.fromisoformat(
                start_text
            )

            end_date = date.fromisoformat(
                end_text
            )

            if end_date < start_date:
                raise ValueError(
                    f"Invalid date range for {title}"
                )

            selected_dates = None

        races = discover_championship_races(
            results_dir,
            start_date,
            end_date,
            race_type,
            sundays_only=config.get(
                "sundays_only",
                True,
            ),
        )

        if selected_dates is not None:

            races = [
                item
                for item in races
                if item[0] in selected_dates
            ]

        if not races:

            compiled[key] = {
                "title": title,
                "status": "no_results",
            }

            continue

        standings, summary = (
            build_fleet_championship_standings(
                races,
                "all",
                config,
                discard_profile=profile_name,
            )
        )

        compiled[key] = {
            "title": title,
            "status": "compiled",
            "standings": standings,
            "summary": summary,
        }

    return compiled

def compile_wednesday_championships(
    config,
    results_dir,
    sailors_csv="data/reference/sailors.csv",
    multi_boat_lookup=None,
    ):
    """
    Compile Wednesday Pursuit, Gold, Silver
    and Bronze championships.

    All four use archived WEDS race results.
    """
    from datetime import date

    wed_config = config["wednesday"]

    if multi_boat_lookup is None:
        multi_boat_lookup = load_multi_boat_helms()

    start_date = date.fromisoformat(
        wed_config["start"]
    )

    end_date = date.fromisoformat(
        wed_config["end"]
    )

    races = discover_championship_races(
        results_dir,
        start_date,
        end_date,
        wed_config["race_type"],
        sundays_only=False,
        wednesdays_only=True,
    )

    if not races:
        return {}

    competitor_fleets = (
        load_wednesday_fleet_membership(
            sailors_csv,
            multi_boat_lookup=multi_boat_lookup,
        )
    )

    championships = {
        "pursuit": {
            "fleet_name": "all",
            "scoring_mode": wed_config[
                "overall_scoring_mode"
            ],
        },
        "gold": {
            "fleet_name": "gold",
            "scoring_mode": "helm",
        },
        "silver": {
            "fleet_name": "silver",
            "scoring_mode": "helm",
        },
        "bronze": {
            "fleet_name": "bronze",
            "scoring_mode": "helm",
        },
    }

    compiled = {}

    for name, settings in championships.items():

        standings, summary = (
            build_fleet_championship_standings(
                races,
                settings["fleet_name"],
                config,
                discard_profile=wed_config[
                    "discard_profile"
                ],
                wednesday_fleets=competitor_fleets,
                scoring_mode_override=settings[
                    "scoring_mode"
                ],
                multi_boat_lookup=multi_boat_lookup,
            )
        )

        compiled[name] = {
            "standings": standings,
            "summary": summary,
        }

    return compiled

def build_championship_dashboard(
    config,
    results_dir,
    eligibility_df,
    include_personal=False,
    sailors_csv="data/reference/sailors.csv",
):
    """
    Assemble championship standings for the dashboard.

    Returns results in memory.
    Does not write or modify files.
    """

    dashboard = {
        "season": config["season"],
        "periods": {},
        "wednesday": {},
        "special": {},
        "opens": config.get("opens", {}),
    }

    #
    # Chronological ordering of special competitions.
    #
    dashboard["special_order"] = {}

    for key, competition in config.get(
        "special_competitions", {}
    ).items():

        dates = competition.get("dates")

        if dates:
            sort_date = min(dates)
        else:
            sort_date = competition.get(
                "start",
                "9999-12-31",
            )

        dashboard["special_order"][key] = sort_date


    #
    # Overall, Spring and Autumn.
    #

    for period_name in (
        "overall",
        "spring",
        "autumn",
    ):

        compiled = compile_period_championships(
            period_name,
            config,
            results_dir,
            eligibility_df,
        )

        dashboard["periods"][
            period_name
        ] = compiled

    #
    # Overall Personal Handicap only.
    #

    if include_personal:

        personal = compile_overall_personal_handicap(
            config,
            results_dir,
        )

        dashboard["periods"][
            "overall"
        ]["personal_handicap"] = personal

    #
    # Wednesday Pursuit, Gold, Silver and Bronze.
    #
    dashboard["wednesday"] = (
        compile_wednesday_championships(
            config,
            results_dir,
            sailors_csv=sailors_csv,
        )
    )

    #
    # Winter, Penguins and Trophy Days.
    #

    dashboard["special"] = (
        compile_special_competitions(
            config,
            results_dir,
        )
    )

    return dashboard

if __name__ == "__main__":

    config = load_championship_config()

    print(
        "Championship configuration loaded."
    )

    print(
        f"Season: {config['season']}"
    )

    print(
        f"Scoring mode: {config['scoring_mode']}"
    )

    for name, profile in config[
        "discard_profiles"
    ].items():

        print(
            f"\n{name}:"
        )

        for races in [
            1, 2, 3, 4, 5,
            6, 7, 8, 9, 10,
        ]:

            print(
                f"  {races} races: "
                f"{calculate_discards(races, profile)} discards"
            )

    print(
        "\nSynthetic championship inventory:"
    )

    print_championship_inventory(
        config,
        "tests/fixtures/championships/results",
    )