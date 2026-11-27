/* =============================================================================
   WEEK 11 MODEL DIAGNOSTICS - SAS VERSION (classic PROC REG style)

   Model:
       automation_pct = b0 + b1*api + b2*log_volume + b3*unclassified_pct
                         + b4*work_pct + e

   Input: tables/week11_panel.csv
          (produced by: python src/export_week11_panel.py)
          One row per O*NET task x platform (api = 1 for 1P API, 0 for Claude.ai).

   BEFORE RUNNING: change the %LET PATH line below to the full path of your
   cloned repository on your machine.
   ============================================================================= */

%let path = /path/to/anthropic-economic-index-capstone;  /* <-- EDIT THIS */

/* Clear any leftover TITLE from an earlier run in this SAS session - a TITLE
   statement stays active for every later step until replaced or cleared,
   which is why an old title can appear on output that has no TITLE of its
   own. Every PROC step below sets its own title explicitly, so none of them
   should inherit a stale one; this is just a safety reset. */
title;

/* ---------------------------------------------------------------------------
   0. IMPORT
   --------------------------------------------------------------------------- */
proc import datafile="&path./tables/week11_panel.csv"
    out = panel
    dbms = csv
    replace;
    getnames = yes;
run;

/* ---------------------------------------------------------------------------
   1. MAIN MODEL
      VIF          -> variance inflation factors (multicollinearity)
      PLOT R.*NPP. -> normal probability plot of residuals
      PLOT R.*P.   -> residuals vs predicted values (homoskedasticity check)
      OUTPUT       -> saves residuals/predicted to a dataset (no printing)

      NOTE: the course example also used R / CLM / CLI / INFLUENCE. Those
      print a full observation-by-observation table (predicted value, CI,
      residual, Cook's D, ...) for every row. That's fine for N=56, but with
      N=2,718 it alone produces 100+ pages of output - that's the huge PDF
      you got. OUTPUT already saves what we need (resid, pred) without
      printing it, so those four options are left out here.
   --------------------------------------------------------------------------- */
proc reg data=panel;
    model automation_pct = api log_volume unclassified_pct work_pct / vif;
    plot r.*npp.;
    plot r.*p.;
    output out=panel2 r=resid p=pred;
    title "Main model: automation_pct (original, untransformed)";
run;
quit;

/* ---------------------------------------------------------------------------
   2. NORMALITY OF RESIDUALS
   --------------------------------------------------------------------------- */
proc univariate data=panel2 normal;
    var resid;
    title "Normality check: automation_pct (original) model";
run;
/* Look at the "Tests for Normality" table (Shapiro-Wilk W and its p-value).
   p < 0.05 => residuals depart from normality. Also check Skewness/Kurtosis
   and the histogram/Q-Q plot PROC UNIVARIATE prints alongside the table. */

/* ---------------------------------------------------------------------------
   3. HOMOSKEDASTICITY - manual Breusch-Pagan test
      Square the residuals and regress them on the same predictors. If the
      squared residuals are systematically related to X's, the error
      variance is not constant (heteroskedasticity).
   --------------------------------------------------------------------------- */
data panel3;
    set panel2;
    resid2 = resid**2;
run;

proc reg data=panel3;
    model resid2 = api log_volume unclassified_pct work_pct;
    title "Test of equality of variances: automation_pct (original) model";
run;
quit;
/* Breusch-Pagan statistic = n * R-square of this auxiliary regression,
   distributed chi-square with df = number of predictors (4 here).
   Compute it by hand from the PROC REG output above:
       BP = nobs * r_square;   then compare to chi-square(4) critical value
       (e.g. 9.49 at alpha = 0.05), or get the p-value with:
           data _null_;
               bp = <nobs> * <r_square from output above>;
               p  = 1 - probchi(bp, 4);
               put bp= p=;
           run;
   Simpler check: just look at the overall F-test (Model line) of this
   RESID2 regression in the PROC REG output - if it's significant
   (p < 0.05), that alone already indicates heteroskedasticity.

   RESULT (your run): F = 56.82, p < .0001  ->  heteroskedasticity confirmed.
   Next step below: variance stabilizing transformation of the dependent
   variable, same method as in the course Food Stamp example. */

/* =============================================================================
   4. VARIANCE STABILIZING TRANSFORMATION
      Same idea as the Food Stamp example: transform the dependent variable,
      refit, and re-check normality/homoskedasticity on the NEW residuals.

      automation_pct is a percentage (0-100), so:
        SQRTY = SQRT(automation_pct)       -> fine even when automation_pct = 0
        LNY   = LOG(automation_pct + 1)     -> "+1" avoids LOG(0) if any task
                                                has automation_pct exactly 0
   ============================================================================= */
data panel_t;
    set panel;
    lny   = log(automation_pct + 1);
    sqrty = sqrt(automation_pct);
run;

/* ---- 4a. Log transformation (same order as the course example: LOG first) --- */
proc reg data=panel_t;
    model lny = api log_volume unclassified_pct work_pct / vif;
    plot r.*npp.;
    plot r.*p.;
    output out=panel_t2 r=resid_log p=pred_log;
    title "Main model: LOG(automation_pct + 1)";
run;
quit;

proc univariate data=panel_t2 normal;
    var resid_log;
    title "Normality check: LOG(automation_pct + 1) model";
run;

data panel_t3;
    set panel_t2;
    resid_log2 = resid_log**2;
run;

proc reg data=panel_t3;
    model resid_log2 = api log_volume unclassified_pct work_pct;
    title "Test of equality of variances: LOG(automation_pct + 1) model";
run;
quit;

/* ---- 4b. Square-root transformation (course example runs this second) ------- */
proc reg data=panel_t;
    model sqrty = api log_volume unclassified_pct work_pct / vif;
    plot r.*npp.;
    plot r.*p.;
    output out=panel_t4 r=resid_sqrt p=pred_sqrt;
    title "Main model: SQRT(automation_pct)";
run;
quit;

proc univariate data=panel_t4 normal;
    var resid_sqrt;
    title "Normality check: SQRT(automation_pct) model";
run;

data panel_t5;
    set panel_t4;
    resid_sqrt2 = resid_sqrt**2;
run;

proc reg data=panel_t5;
    model resid_sqrt2 = api log_volume unclassified_pct work_pct;
    title "Test of equality of variances: SQRT(automation_pct) model";
run;
quit;

title;  /* clear the title so nothing from this script leaks into later work */

/* HOW TO COMPARE THE THREE VERSIONS (original, log, sqrt):
   For each, look at:
     - Shapiro-Wilk p-value (PROC UNIVARIATE)              -> higher/non-sig is better
     - Breusch-Pagan F / p-value (last PROC REG each time)  -> higher p (non-sig) is better
     - R.*NPP. plot straightness, R.*P. plot (no funnel)    -> visual check
   Pick whichever transformation brings both tests closer to "not significant"
   (p > 0.05), or at least clearly improves them versus the original model.
   If NEITHER transformation helps much, that's a valid finding too: report
   that cluster-robust SEs (already used in the Python/main analysis) are
   the appropriate remedy instead of transforming the model. */
