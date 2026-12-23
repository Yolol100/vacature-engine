#!/usr/bin/env python3
"""Prepare the selected V5 policy through the existing root-owned release helper.

Do not run until this exact candidate is released, registered in connector_task,
the controller Config is synced, and a separately authorized operator controls
the idle VPS. This helper does not grant new hosts or restart a service.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from vacature_engine.current_search_policy import V5_PROFILE
from regenerate_v4_policy import main

if __name__ == "__main__":
    raise SystemExit(main(policy=V5_PROFILE,
                          expected_plan={"target": 5, "max_age": 30, "salary_floor_eur": 2500.0},
                          ready_state="v5_ready",
                          plan_name="plan-local-v5.json", exact_egress_hosts=True,
                          require_exact_snapshot=True))
