"""blend_main: which NFL game probability is the MAIN number on the advisory sheet, the learned blend or the model.

The blend is the one picks.py already stores (p_blend): p = sigmoid(w0 + w1*logit(market) + w2*logit(model)),
with weights refitted at every `picks.py make` on earlier finished games only (walk-forward, no leakage). On
2014-2026 it scored Brier 0.2117 vs the model's 0.2176 (13 of 13 seasons better), about the same as the market.
james approved making it the main NFL number on 2026-12-01 (advisory only; picks.py and the frozen control are
unchanged).

Automatic rollback: every graded NFL pick is scored twice (calibration_log variants 'model' and 'blend'). Over the
last ROLLBACK_N verified pre-game picks that have both grades, if the blend's mean Brier is worse than the model's,
the main number falls back to the model until the blend catches up again. Fewer than ROLLBACK_N such picks: blend
stays main (its long history is the evidence). Nothing here changes a model, a stake or a stored pick.
"""
ROLLBACK_N = 50


def status(conn, n=ROLLBACK_N):
    rows = conn.execute(
        "SELECT m.brier AS bm, b.brier AS bb FROM forecast_grades m JOIN forecast_grades b "
        "ON b.kind='game' AND b.variant='blend' AND b.ref_id=m.ref_id "
        "WHERE m.kind='game' AND m.variant='model' AND m.sport='nfl' AND m.verified_pregame=1 "
        "ORDER BY m.created_utc DESC, m.ref_id DESC LIMIT ?", (n,)).fetchall()
    k = len(rows)
    d = None if not k else sum(r["bb"] - r["bm"] for r in rows) / k
    if k < n:
        main, why = "blend", f"blend is main; rollback check starts at {n} graded picks (have {k})"
    elif d > 0:
        main, why = "model", f"ROLLED BACK to model: blend Brier worse by {d:+.4f} over the last {k} graded picks"
    else:
        main, why = "blend", f"blend is main; Brier vs model {d:+.4f} over the last {k} graded picks"
    return dict(main=main, n=k, need=n, blend_minus_model_brier=None if d is None else round(d, 5), reason=why)


def main_prob(p_model, p_blend, st):
    """Probability (same side as the inputs) to show as the main number, and where it came from."""
    if p_blend is None or st["main"] != "blend":
        return p_model, "model" if p_blend is not None else "model (no market price, so no blend)"
    return p_blend, "blend"
