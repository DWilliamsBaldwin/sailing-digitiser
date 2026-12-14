#!/usr/bin/env python3

import sys
from pathlib import Path
from datetime import date
from tempfile import TemporaryDirectory

import pandas as pd

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "src"),
)

from fleet_championships import (
    load_championship_config,
    compile_wednesday_championships,
)


def test_wednesday_championships():

    config = load_championship_config()

    with TemporaryDirectory() as tmp:

        root = Path(tmp)
        results_dir = root / "results"
        results_dir.mkdir()

        sailors_csv = root / "sailors.csv"

        sailors = pd.DataFrame([
            {
                "CompetitorID": "TESTG1",
                "Wed Fleet": "G",
            },
            {
                "CompetitorID": "TESTG2",
                "Wed Fleet": "G",
            },
            {
                "CompetitorID": "TESTS1",
                "Wed Fleet": "S",
            },
            {
                "CompetitorID": "TESTS2",
                "Wed Fleet": "S",
            },
            {
                "CompetitorID": "TESTB1",
                "Wed Fleet": "B",
            },
        ])

        sailors.to_csv(
            sailors_csv,
            index=False,
        )

        multi_boat_lookup = {
            "TESTG1": "TESTG1",
            "TESTG2": "TESTG1",
        }

        race_results = [
            [
                ("TESTG1", "Test Gold Helm", "ILCA 4", 1),
                ("TESTS1", "Test Silver Helm", "COMET", 2),
                ("TESTB1", "Test Bronze Helm", "GP14", 3),
            ],
            [
                ("TESTS1", "Test Silver Helm", "COMET", 1),
                ("TESTG2", "Different Gold Name", "ILCA 6", 2),
                ("TESTB1", "Test Bronze Helm", "GP14", 3),
            ],
            [
                ("TESTB1", "Test Bronze Helm", "GP14", 1),
                ("TESTG1", "Test Gold Helm", "ILCA 4", 2),
                ("TESTS2", "Another Silver Helm", "COMET", 3),
            ],
        ]

        for race_index, entries in enumerate(
            race_results,
            start=1,
        ):

            rows = []

            for competitor_id, helm, boat, position in entries:

                rows.append({
                    "competitor_id": competitor_id,
                    "helm": helm,
                    "boat_type": boat,
                    "sail_number": competitor_id,
                    "crew": "",
                    "corrected_position": position,
                    "race_status": "",
                })

            race_df = pd.DataFrame(rows)

            race_date = date(2027, 4, 7 + 7 * (race_index - 1))

            path = results_dir / (
                f"Race1_WEDS_{race_date.strftime('%d%m%Y')}_results.xlsx"
            )

            race_df.to_excel(
                path,
                index=False,
            )

        # Helm-based Wednesday Pursuit

        config["wednesday"]["overall_scoring_mode"] = "helm"

        compiled = compile_wednesday_championships(
            config,
            results_dir,
            sailors_csv=sailors_csv,
            multi_boat_lookup=multi_boat_lookup,
        )

        assert set(compiled) == {
            "pursuit",
            "gold",
            "silver",
            "bronze",
        }

        assert compiled["gold"]["summary"]["entries"] == 1
        assert compiled["silver"]["summary"]["entries"] == 2
        assert compiled["bronze"]["summary"]["entries"] == 1

        gold = compiled["gold"]["standings"]

        assert len(gold) == 1
        assert gold.iloc[0]["identity"] == "TESTG1"

        # Boat-based Wednesday Pursuit

        config["wednesday"]["overall_scoring_mode"] = "boat"

        compiled_boat = compile_wednesday_championships(
            config,
            results_dir,
            sailors_csv=sailors_csv,
            multi_boat_lookup=multi_boat_lookup,
        )

        pursuit = compiled_boat["pursuit"]["standings"]

        assert {
            "TESTG1",
            "TESTG2",
        }.issubset(
            set(pursuit["identity"])
        )

        assert len(compiled_boat["gold"]["standings"]) == 1

    print("PASS: Wednesday championship integration")


if __name__ == "__main__":
    test_wednesday_championships()