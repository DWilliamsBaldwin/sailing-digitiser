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
    build_fleet_championship_standings,
)


def test_multi_boat_standings():

    config = load_championship_config()

    competitors = [
        ("WFSC0037", "Rich Moss", "ILCA 4", "4001"),
        ("WFSC0031", "Richard Moss", "ILCA 6", "6001"),
        ("WFSC0041", "R. Moss", "ILCA 7", "7001"),
    ]

    with TemporaryDirectory() as tmp:

        race_files = []

        for index, competitor in enumerate(competitors):

            competitor_id, helm, boat, sail = competitor

            race_df = pd.DataFrame([
                {
                    "competitor_id": competitor_id,
                    "boat_type": boat,
                    "sail_number": sail,
                    "helm": helm,
                    "crew": "",
                    "corrected_position": 1,
                    "race_status": "",
                }
            ])

            path = Path(tmp) / f"race_{index + 1}.xlsx"

            race_df.to_excel(
                path,
                index=False,
            )

            race_files.append(
                (
                    date(2027, 4, index + 1),
                    1,
                    path,
                )
            )

        # Helm-based Laser championship

        laser_standings, laser_summary = (
            build_fleet_championship_standings(
                race_files,
                "laser",
                config,
            )
        )

        assert laser_summary["entries"] == 1
        assert len(laser_standings) == 1

        laser = laser_standings.iloc[0]

        assert laser["identity"] == "WFSC0037"
        assert int(laser["Total Score"]) == 3
        assert int(laser["Net Score"]) == 2

        # Boat-based overall championship

        boat_standings, boat_summary = (
            build_fleet_championship_standings(
                race_files,
                "all",
                config,
            )
        )

        assert boat_summary["entries"] == 3
        assert len(boat_standings) == 3

        assert set(boat_standings["identity"]) == {
            "WFSC0037",
            "WFSC0031",
            "WFSC0041",
        }

    print("PASS: Multi-boat championship standings")


if __name__ == "__main__":
    test_multi_boat_standings()