#!/usr/bin/env python3

import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "src"),
)

from fleet_championships import (
    load_multi_boat_helms,
    get_championship_identity,
)


def test_multi_boat_helms():

    lookup = load_multi_boat_helms()

    config = {
        "scoring_mode": "boat",
    }

    competitors = [
        ("WFSC0037", "Rich Moss"),
        ("WFSC0031", "Richard Moss"),
        ("WFSC0041", "R. Moss"),
    ]

    # Helm-based championship
    helm_identities = [
        get_championship_identity(
            {
                "competitor_id": competitor_id,
                "helm": helm,
            },
            "laser",
            config,
            lookup,
        )
        for competitor_id, helm in competitors
    ]

    assert len(set(helm_identities)) == 1, (
        f"Expected one helm identity, got {helm_identities}"
    )

    # Boat-based championship
    boat_identities = [
        get_championship_identity(
            {
                "competitor_id": competitor_id,
                "helm": helm,
            },
            "all",
            config,
            lookup,
        )
        for competitor_id, helm in competitors
    ]

    assert len(set(boat_identities)) == 3, (
        f"Expected three boat identities, got {boat_identities}"
    )

    print("PASS: Multi-boat helm identity mapping")

def test_multi_boat_eligibility():

    import pandas as pd
    from tempfile import TemporaryDirectory

    from fleet_championships import (
        load_championship_eligibility,
        select_eligible_championship_entries,
    )

    with TemporaryDirectory() as tmp:

        sailors_path = Path(tmp) / "sailors.csv"

        sailors = pd.DataFrame([
            {
                "CompetitorID": "WFSC0037",
                "Helm Name": "Rich Moss",
                "Women": "Y",
                "Junior": "N",
            },
            {
                "CompetitorID": "WFSC0031",
                "Helm Name": "Richard Moss",
                "Women": "N",
                "Junior": "N",
            },
        ])

        sailors.to_csv(
            sailors_path,
            index=False,
        )

        config = {
            "eligibility_columns": {
                "women": "Women",
                "junior": "Junior",
            }
        }

        eligibility = load_championship_eligibility(
            sailors_path,
            config,
        )

        race_df = pd.DataFrame([
            {
                "competitor_id": "WFSC0031",
                "helm": "Richard Moss",
                "boat_type": "ILCA 6",
            },
        ])

        selected = select_eligible_championship_entries(
            race_df,
            "women",
            eligibility,
        )

        assert len(selected) == 1, (
            "Mapped helm was incorrectly excluded"
        )

    print("PASS: Multi-boat eligibility")

if __name__ == "__main__":
    test_multi_boat_helms()
    test_multi_boat_eligibility()