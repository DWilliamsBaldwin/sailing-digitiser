#!/usr/bin/env python3

import pandas as pd
from pathlib import Path

def load_sailors():

    sailors_df = pd.read_csv(
        "data/reference/sailors.csv",
        dtype=str,
        index_col=False,
    )

    sailors_df["Sail No"] = (
        sailors_df["Sail No"]
        .astype(str)
        .str.strip()
    )

    return sailors_df

def build_fleet(sailors_df):

    fleet = []

    while True:

        sail = input(
            "\nSail number "
            "(blank to finish): "
        ).strip()

        if sail == "":
            break

        matches = sailors_df[
            sailors_df["Sail No"] == sail
        ]

        if len(matches) >= 1:

            if len(matches) == 1:
                sailor = matches.iloc[0]

            else:
                print(
                    f"\nFound {len(matches)} registrations "
                    f"for sail number {sail}:"
                )

                for index, (_, candidate) in enumerate(
                    matches.iterrows(),
                    start=1,
                ):
                    print(
                        f"{index} - "
                        f"{candidate['CompetitorID']} | "
                        f"{candidate['Class']} | "
                        f"{candidate['Helm Name']}"
                    )

                choice = input(
                    "\nSelect registration number: "
                ).strip()

                if (
                    not choice.isdigit()
                    or not 1 <= int(choice) <= len(matches)
                ):
                    print("Invalid selection. Sailor not added.")
                    continue

                sailor = matches.iloc[int(choice) - 1]



            boat_type = sailor["Class"]

            if boat_type.upper().startswith("ILCA"):

                print("\nSelect rig:")

                print("1/4 - ILCA 4")
                print("2/6 - ILCA 6")
                print("3/7 - ILCA 7")

                choice = input(
                    "Choice: "
                ).strip()

                rig_lookup = {
                    "1": "ILCA 4",
                    "2": "ILCA 6",
                    "3": "ILCA 7",
                    "4": "ILCA 4",
                    "6": "ILCA 6",
                    "7": "ILCA 7",
                }

                boat_type = rig_lookup.get(
                    choice,
                    "ILCA 7",
                )


            print("\nFound:")

            print(
                f"Sail: {sail}"
            )

            print(
                f"Helm: "
                f"{sailor['Helm Name']}"
            )

            print(
                f"Crew: "
                f"{sailor['Crew Name']}"
            )

            print(
                f"Class: "
                f"{sailor['Class']}"
            )


            confirm = input(
                "\nUse this sailor? "
                "(Y/N): "
            ).strip().upper()

            if confirm == "Y":

                fleet.append(
                    {
                        "competitor_id": sailor["CompetitorID"],
                        "sail_number": sail,
                        "helm": sailor["Helm Name"],
                        "crew": sailor["Crew Name"],
                        "boat_type": boat_type,
                    }
                )

            else:

                helm = input(
                    "Correct helm: "
                ).strip()

                crew = input(
                    "Correct crew: "
                ).strip()

                boat_type = input(
                    "Correct class: "
                ).strip()

                fleet.append(
                    {
                        "competitor_id": sailor["CompetitorID"],
                        "sail_number": sail,
                        "helm": helm,
                        "crew": crew,
                        "boat_type": boat_type,
                    }
                )


        else:
            print(
                "\nSail number not found."
            )

            add_manual = input(
                "Add sailor manually? "
                "(Y/N): "
            ).strip().upper()

            if add_manual == "Y":
                helm = input(
                    "Helm: "
                ).strip()

                crew = input(
                    "Crew (blank if none): "
                ).strip()

                boat_type = input(
                    "Class: "
                ).strip()

                # Leave this blank for now.
                # build_race_workbook.py will assign the next
                # available WFSC CompetitorID if UPDATE_SAILOR
                # is selected in the validation workbook.
                fleet.append(
                    {
                        "competitor_id": "",
                        "sail_number": sail,
                        "helm": helm,
                        "crew": crew,
                        "boat_type": boat_type,
                    }
                )

    print("\n=== FLEET ===\n")

    for sailor in fleet:

        print(
            f"{sailor['sail_number']} "
            f"{sailor['helm']} "
            f"({sailor['boat_type']})"
        )


    return fleet

def enter_results(
    fleet,
    race_type,
):
    rows = []

    print(
        "\n=== ENTER RESULTS ==="
    )

    for sailor in fleet:

        print(
            f"\n{sailor['sail_number']}"
        )

        print(
            sailor["helm"]
        )

        #
        # PURSUIT
        #
#        if race_type == "PURSUIT":
        if race_type in (
            "PURSUIT",
            "WEDNESDAY PURSUIT",
        ):

            result = input(
                "Finishing position "
                "(1, 2, 3..., DNF, DNS, RET or DSQ): "
            ).strip().upper()

            if result in [
                "DNF",
                "DNS",
                "RET",
                "DSQ",
            ]:

                position = ""
                status = result

            else:

                try:
                    position = int(
                        result
                    )

                    if position < 1:
                        raise ValueError

                    status = "MANUAL_ENTRY"

                except ValueError:

                    raise ValueError(
                        "Invalid finishing position: "
                        f"{result}"
                    )

            rows.append(
                {
                    **sailor,
                    "race_type": race_type,
                    "elapsed_time": "",
                    "total_laps": 0,
                    "finishing_position": position,
                    "raw_sail_number":
                        sailor["sail_number"],
                    "raw_helm":
                        sailor["helm"],
                    "raw_crew":
                        sailor["crew"],
                    "raw_boat_type":
                        sailor["boat_type"],
                    "corrected_sail_number":
                        sailor["sail_number"],
                    "corrected_helm":
                        sailor["helm"],
                    "corrected_crew":
                        sailor["crew"],
                    "corrected_class":
                        sailor["boat_type"],
                    "confidence": 1.0,
                    "status": status,
                }
            )

            continue

        #
        # HANDICAP
        #
        elapsed = input(
            "Elapsed time "
            "(MM:SS, DNF, DNS, RET or DSQ): "
        ).strip().upper()

        if "." in elapsed:

            elapsed = elapsed.replace(
                ".",
                ":",
            )

        if elapsed in [
            "DNF",
            "DNS",
            "RET",
                "DSQ",
        ]:

            rows.append(
                {
                    **sailor,
                    "race_type": race_type,
                    "elapsed_time": elapsed,
                    "total_laps": 0,
                    "finishing_position": "",
                    "raw_sail_number":
                        sailor["sail_number"],
                    "raw_helm":
                        sailor["helm"],
                    "raw_crew":
                        sailor["crew"],
                    "raw_boat_type":
                        sailor["boat_type"],
                    "corrected_sail_number":
                        sailor["sail_number"],
                    "corrected_helm":
                        sailor["helm"],
                    "corrected_crew":
                        sailor["crew"],
                    "corrected_class":
                        sailor["boat_type"],
                    "confidence": 1.0,
                    "status": elapsed,
                }
            )

            continue

        laps = input(
            "Laps sailed: "
        ).strip()

        rows.append(
            {
                **sailor,
                "race_type": race_type,
                "elapsed_time": elapsed,
                "total_laps": int(laps),
                "finishing_position": "",
                "raw_sail_number":
                    sailor["sail_number"],
                "raw_helm":
                    sailor["helm"],
                "raw_crew":
                    sailor["crew"],
                "raw_boat_type":
                    sailor["boat_type"],
                "corrected_sail_number":
                    sailor["sail_number"],
                "corrected_helm":
                    sailor["helm"],
                "corrected_crew":
                    sailor["crew"],
                "corrected_class":
                    sailor["boat_type"],
                "confidence": 1.0,
                "status": "MANUAL_ENTRY",
            }
        )

    return pd.DataFrame(
        rows
    )


def write_validation_file(df, race_name):

    output_dir = Path(
        "output"
    )

    output_dir.mkdir(
        exist_ok=True
    )

    output_file = (
        output_dir
        / f"{race_name}_validation.xlsx"
    )

    validation_df = df[
        [
            "competitor_id",
            "sail_number",
            "helm",
            "crew",
            "boat_type",
            "race_type",
            "elapsed_time",
            "total_laps",
            "finishing_position",
            "status",
        ]
    ].copy()

    validation_df.to_excel(
        output_file,
        index=False,
    )

    print(
        f"\nCreated "
        f"{output_file}"
    )



if __name__ == "__main__":

    print(
        "This module is intended "
        "to be called from "
        "run_workflow.py"
    )

if __name__ == "__main__":

    sailors_df = load_sailors()

    fleet = build_fleet(
        sailors_df
    )

    results_df = enter_results(
        fleet,
        "HANDICAP",
    )

    write_validation_file(
        results_df,
        "test_race",
    )

