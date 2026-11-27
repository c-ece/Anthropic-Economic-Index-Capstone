"""
WEEK 11 MODEL DIAGNOSTICS
=========================
Model being checked (your Week 11 "(2) + work_pct" specification):

    automation_pct = b0 + b1*api + b2*log_volume + b3*unclassified_pct
                      + b4*work_pct + e

This script is self-contained (it re-reads the raw CSVs and rebuilds the
panel the same way w11_build_panel() does in profile.py), so you don't need
to run profile.py first. It only needs the February 2026 release files to be
in data/.

It checks the four things most people check after fitting an OLS model:

  1. Normality of residuals       -> Shapiro-Wilk, Jarque-Bera, Q-Q plot
  2. Homoskedasticity             -> Breusch-Pagan, White test, resid-vs-fitted plot
  3. Multicollinearity            -> VIF for every regressor
  4. Functional form / linearity  -> Ramsey RESET test + Box-Tidwell-style
                                      power-transform test for each continuous
                                      regressor (log_volume, unclassified_pct,
                                      work_pct)

Run from the repository root:
    python src/diagnostics.py

Outputs:
  - Printed test statistics and p-values for everything above
  - figures/diag_qq_plot.png
  - figures/diag_residuals_vs_fitted.png
  - figures/diag_residuals_vs_predictors.png
"""

import glob
import os

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
import matplotlib.pyplot as plt
from scipy import stats
from statsmodels.stats.diagnostic import het_breuschpagan, het_white, linear_reset
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.graphics.gofplots import qqplot

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA_DIR = os.path.join(ROOT, "data")
FIG_DIR = os.path.join(ROOT, "figures")
os.makedirs(FIG_DIR, exist_ok=True)

COLLAB_TYPES = ["directive", "feedback loop", "learning", "task iteration", "validation"]
AUTOMATION = ["directive", "feedback loop"]
AUGMENTATION = ["learning", "task iteration", "validation"]

# Same release tokens as w9_find_csv / W9_RELEASES["2026-02"] in profile.py
RELEASE = {"claude": "claude_ai_2026-02-05_to_2026-02-12", "api": "1p_api_2026-02-05_to_2026-02-12"}


def find_csv(token):
    hits = [p for p in glob.glob(os.path.join(DATA_DIR, "*.csv")) if token in os.path.basename(p)]
    if not hits:
        present = sorted(os.path.basename(p) for p in glob.glob(os.path.join(DATA_DIR, "*.csv")))
        raise FileNotFoundError(
            f"No CSV matching '{token}' in {DATA_DIR}. Files present: {present or 'none'}"
        )
    return sorted(hits, key=len)[0]


def wide(df, facet, variable):
    rows = df[(df["geography"] == "global") & (df["facet"] == facet) & (df["variable"] == variable)].copy()
    split = rows["cluster_name"].str.rsplit("::", n=1, expand=True)
    rows["task"], rows["label"] = split[0], split[1]
    return rows.pivot_table(index="task", columns="label", values="value", aggfunc="sum").fillna(0.0)


def build_platform_table(df, platform_name):
    shares = wide(df, "onet_task::collaboration", "onet_task_collaboration_pct")
    for col in COLLAB_TYPES + ["none", "not_classified"]:
        if col not in shares.columns:
            shares[col] = 0.0

    out = pd.DataFrame(index=shares.index)
    out["automation_pct"] = shares[AUTOMATION].sum(axis=1)
    out["augmentation_pct"] = shares[AUGMENTATION].sum(axis=1)
    out["unclassified_pct"] = shares[["none", "not_classified"]].sum(axis=1)

    use_case = wide(df, "onet_task::use_case", "onet_task_use_case_pct")
    for col in ["work", "personal", "coursework"]:
        out[f"{col}_pct"] = use_case.reindex(out.index).get(col)

    counts = df[(df["geography"] == "global") & (df["facet"] == "onet_task") & (df["variable"] == "onet_task_count")]
    out["volume"] = counts.set_index("cluster_name")["value"].reindex(out.index)

    out["platform"] = platform_name
    out["api"] = 1 if platform_name == "1P API" else 0
    return out.reset_index()


def classified(tab):
    return set(tab.loc[tab["automation_pct"] + tab["augmentation_pct"] > 0, "task"])


def build_panel():
    api = pd.read_csv(find_csv(RELEASE["api"]), low_memory=False)
    claude = pd.read_csv(find_csv(RELEASE["claude"]), low_memory=False)

    api_tab = build_platform_table(api, "1P API")
    claude_tab = build_platform_table(claude, "Claude.ai")

    matched = classified(api_tab) & classified(claude_tab)

    panel = pd.concat([api_tab, claude_tab], ignore_index=True)
    panel = panel[panel["task"].isin(matched)]
    panel = panel.dropna(subset=["volume", "work_pct"])
    panel = panel[panel["task"].map(panel["task"].value_counts()) == 2]
    panel["log_volume"] = np.log(panel["volume"])
    return panel


# =============================================================================
# MAIN
# =============================================================================

def main():
    panel = build_panel()
    groups = pd.factorize(panel["task"])[0]
    print(f"Panel: {len(panel):,} observations ({panel['task'].nunique():,} tasks x 2 platforms)\n")

    FORMULA = "automation_pct ~ api + log_volume + unclassified_pct + work_pct"

    # Fit twice: residuals are IDENTICAL either way (the covariance type only
    # changes the standard errors, not the fitted values/residuals), so we
    # just need the plain model for diagnostics and report the clustered
    # version for the actual coefficients/SEs.
    plain = smf.ols(FORMULA, data=panel).fit()
    clustered = smf.ols(FORMULA, data=panel).fit(cov_type="cluster", cov_kwds={"groups": groups})

    print("=" * 78)
    print("MODEL (clustered SE by task, for reference)")
    print("=" * 78)
    print(clustered.summary())

    resid = plain.resid
    fitted = plain.fittedvalues

    # -------------------------------------------------------------------
    # 1. NORMALITY OF RESIDUALS
    # -------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("1. NORMALITY OF RESIDUALS")
    print("=" * 78)

    # Shapiro-Wilk is only reliable up to ~5000 obs; subsample if larger.
    sw_sample = resid if len(resid) <= 5000 else resid.sample(5000, random_state=0)
    sw_stat, sw_p = stats.shapiro(sw_sample)
    print(f"Shapiro-Wilk:      W = {sw_stat:.4f}, p = {sw_p:.3e}")

    jb_stat, jb_p, skew, kurt = sm.stats.jarque_bera(resid)
    print(f"Jarque-Bera:       JB = {jb_stat:.4f}, p = {jb_p:.3e}  (skew={skew:.3f}, kurtosis={kurt:.3f})")
    print("  -> p < 0.05 in either test means residuals depart from normality.")
    print("  -> With N this large, small/meaningless deviations can still be 'significant';")
    print("     look at the Q-Q plot and skew/kurtosis values themselves, not just the p-value.")

    qqplot(resid, line="s")
    plt.title("Q-Q plot of residuals")
    plt.savefig(os.path.join(FIG_DIR, "diag_qq_plot.png"), dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: figures/diag_qq_plot.png")

    # -------------------------------------------------------------------
    # 2. HOMOSKEDASTICITY
    # -------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("2. HOMOSKEDASTICITY")
    print("=" * 78)

    exog = plain.model.exog
    bp_stat, bp_p, bp_f, bp_fp = het_breuschpagan(resid, exog)
    print(f"Breusch-Pagan:     LM = {bp_stat:.4f}, p = {bp_p:.3e}")

    white_stat, white_p, white_f, white_fp = het_white(resid, exog)
    print(f"White test:        LM = {white_stat:.4f}, p = {white_p:.3e}")
    print("  -> p < 0.05 means heteroskedasticity is present.")
    print("  -> You already use cov_type='cluster' (clustered by task), which is robust to both")
    print("     heteroskedasticity AND within-task correlation, so even if these tests reject,")
    print("     your reported SEs/p-values are still valid. This is mainly a diagnostic check,")
    print("     not something that forces you to change the model.")

    plt.figure(figsize=(7, 5))
    plt.scatter(fitted, resid, alpha=0.4, s=12)
    plt.axhline(0, color="black", linewidth=1)
    plt.xlabel("Fitted values")
    plt.ylabel("Residuals")
    plt.title("Residuals vs Fitted")
    plt.tight_layout()
    plt.savefig(os.path.join(FIG_DIR, "diag_residuals_vs_fitted.png"), dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: figures/diag_residuals_vs_fitted.png")

    # -------------------------------------------------------------------
    # 3. MULTICOLLINEARITY
    # -------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("3. MULTICOLLINEARITY (VIF)")
    print("=" * 78)
    X = plain.model.exog
    names = plain.model.exog_names
    vif = pd.Series(
        [variance_inflation_factor(X, i) for i in range(X.shape[1])], index=names
    )
    print(vif.round(2).to_string())
    print("  -> VIF > 5 (some use 10) suggests a predictor is redundant given the others.")

    # -------------------------------------------------------------------
    # 4. FUNCTIONAL FORM / LINEARITY
    # -------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("4. FUNCTIONAL FORM")
    print("=" * 78)

    # 4a. Ramsey RESET: general test for omitted nonlinearity / wrong functional form.
    reset_res = linear_reset(plain, power=3, use_f=True)
    print(f"Ramsey RESET:      F = {reset_res.fvalue:.4f}, p = {reset_res.pvalue:.3e}")
    print("  -> p < 0.05 suggests the linear specification is missing nonlinear structure")
    print("     (quadratic/cubic terms of the fitted values help explain the residuals).")

    # 4b. Box-Tidwell-style check for each continuous regressor.
    # Classic Box-Tidwell adds X*ln(X) for each continuous X and tests its
    # significance; a significant term means a power transform of X fits
    # better than the raw linear term. log_volume is always > 0 by
    # construction (it's already a log). unclassified_pct and work_pct are
    # percentages that can be exactly 0, where ln(X) is undefined, so we add
    # a small epsilon only for the auxiliary test (does not change the main
    # model).
    print("\nBox-Tidwell-style power-transform check (X * ln(X) added one at a time):")
    EPS = 0.5  # half a percentage point; only for this auxiliary test
    continuous_vars = ["log_volume", "unclassified_pct", "work_pct"]
    bt_rows = []
    for var in continuous_vars:
        aux = panel.copy()
        x = aux[var].clip(lower=EPS) if var != "log_volume" else aux[var]
        if (x <= 0).any():
            x = x - x.min() + EPS
        aux["_bt_term"] = x * np.log(x)
        formula = FORMULA + f" + _bt_term"
        # drop the raw var from exog collision isn't an issue; same var stays in model,
        # we just add the interaction term alongside it.
        m = smf.ols(formula, data=aux).fit()
        bt_rows.append({
            "variable": var,
            "bt_term_coef": m.params["_bt_term"],
            "p_value": m.pvalues["_bt_term"],
        })
    bt_table = pd.DataFrame(bt_rows).set_index("variable")
    print(bt_table.round(4).to_string())
    print("  -> p < 0.05 for a variable's bt_term means its relationship with automation_pct")
    print("     is probably not linear; consider a log/quadratic transform of that variable")
    print("     (log_volume is already log-transformed, so a significant result there would")
    print("     suggest trying log(log_volume)-type transforms are not meaningful - in that")
    print("     case prefer the RESET test and residual-vs-predictor plots instead).")

    # Residuals vs each continuous predictor, to see the shape of any
    # nonlinearity directly (more informative than the p-value alone).
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    for ax, var in zip(axes, continuous_vars):
        ax.scatter(panel[var], resid, alpha=0.4, s=10)
        ax.axhline(0, color="black", linewidth=1)
        ax.set_xlabel(var)
        ax.set_ylabel("Residuals")
    plt.tight_layout()
    plt.savefig(os.path.join(FIG_DIR, "diag_residuals_vs_predictors.png"), dpi=150, bbox_inches="tight")
    plt.close()
    print(f"\n  Saved: figures/diag_residuals_vs_predictors.png")

    print("\nDone.")


if __name__ == "__main__":
    main()
