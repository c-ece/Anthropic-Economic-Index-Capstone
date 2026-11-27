"""
Builds the Week 11 model panel (one row per O*NET task x platform, with
automation_pct, api, log_volume, unclassified_pct, work_pct) and writes it
to a single flat CSV so it can be imported into SAS.

Reuses the exact same data-building logic as src/diagnostics.py (which in
turn mirrors w11_build_panel() in src/profile.py) -- nothing about the
panel construction changes, this just saves it to disk instead of fitting
the model in Python.

Run from the repository root:
    python src/export_week11_panel.py

Output:
    tables/week11_panel.csv
"""

import os

from diagnostics import build_panel, ROOT

TAB_DIR = os.path.join(ROOT, "tables")


def main():
    os.makedirs(TAB_DIR, exist_ok=True)
    panel = build_panel()

    cols = ["task", "platform", "api", "automation_pct", "augmentation_pct",
            "unclassified_pct", "work_pct", "personal_pct", "coursework_pct",
            "volume", "log_volume"]
    cols = [c for c in cols if c in panel.columns]
    out = panel[cols].reset_index(drop=True)

    out_path = os.path.join(TAB_DIR, "week11_panel.csv")
    out.to_csv(out_path, index=False)
    print(f"Wrote {len(out):,} rows ({out['task'].nunique():,} tasks x 2 platforms) to {out_path}")
    print(out.head(6).to_string())


if __name__ == "__main__":
    main()
