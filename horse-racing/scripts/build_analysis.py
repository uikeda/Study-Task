"""過去走データ(縦持ち)から「それ以前の走 → 対象走の指数」を分析する横持ちCSVを作る。

使い方:
  python scripts/build_analysis.py              # 対象=1走前 (2〜5走前が説明側)
  python scripts/build_analysis.py --target 2   # 対象=2走前 (3〜5走前が説明側)
  python scripts/build_analysis.py --all-targets  # 1〜4走前をそれぞれ対象にした行を積む

列の命名:
  tgt_*   対象走。tgt_index が目的変数。tgt_finish/tgt_l3_chase/tgt_l3 も対象走の「結果」なので説明変数に使わない
  prev1_* 対象走の直前の走 (対象=1走前なら2走前)、prev2_* はその前…
  agg_*   prev 全体の集計
"""
import argparse
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
RUN_COLS = ["run_date", "run_venue", "run_surface", "run_distance", "finish", "finish_note", "index", "l3_chase", "l3"]
MAX_RUNS = 5


def build(target: int, races, entries, runs) -> pd.DataFrame:
    rows = []
    for (rid, no), g in runs.groupby(["race_id", "horse_no"]):
        g = g.set_index("runs_ago")
        if target not in g.index:
            continue
        t = g.loc[target]
        ent = entries[(entries.race_id == rid) & (entries.horse_no == no)].iloc[0]
        race = races[races.race_id == rid].iloc[0]
        row = {
            "race_id": rid,
            "horse_no": no,
            "horse_name": ent.horse_name,
            "sex": ent.sex,
            "target_runs_ago": target,
            # 馬齢は1月1日に加算されるので年の差で戻せる
            "tgt_age": ent.age - (race.date.year - t.run_date.year),
            "tgt_date": t.run_date.date(),
            "tgt_month": t.run_date.month,
            "tgt_venue": t.run_venue,
            "tgt_surface": t.run_surface,
            "tgt_distance": t.run_distance,
            "tgt_index": t["index"],
            "tgt_finish": t.finish,
            "tgt_finish_note": t.finish_note,
            "tgt_l3_chase": t.l3_chase,
            "tgt_l3": t.l3,
        }
        prev = []
        for j in range(1, MAX_RUNS - target + 1):
            k = target + j
            p = f"prev{j}_"
            if k in g.index:
                r = g.loc[k]
                prev.append(r)
                for c in RUN_COLS:
                    v = r[c]
                    row[p + c.replace("run_", "")] = v.date() if c == "run_date" else v
                row[p + "days_before"] = (t.run_date - r.run_date).days
                row[p + "dist_diff"] = t.run_distance - r.run_distance
                row[p + "same_venue"] = int(r.run_venue == t.run_venue)
                row[p + "same_surface_dist"] = int(r.run_surface == t.run_surface and r.run_distance == t.run_distance)
            else:
                for c in RUN_COLS:
                    row[p + c.replace("run_", "")] = None
                for c in ["days_before", "dist_diff", "same_venue", "same_surface_dist"]:
                    row[p + c] = None

        pv = pd.DataFrame(prev)
        valid = pv.dropna(subset=["index"]) if len(pv) else pv
        same = valid[(valid.run_surface == t.run_surface) & (valid.run_distance == t.run_distance)] if len(valid) else valid
        row.update({
            "agg_n_prev": len(pv),
            "agg_n_prev_with_index": len(valid),
            "agg_index_mean": valid["index"].mean() if len(valid) else None,
            "agg_index_max": valid["index"].max() if len(valid) else None,
            "agg_index_min": valid["index"].min() if len(valid) else None,
            "agg_l3_chase_mean": valid["l3_chase"].mean() if len(valid) else None,
            "agg_l3_mean": valid["l3"].mean() if len(valid) else None,
            "agg_index_same_dist_mean": same["index"].mean() if len(same) else None,
            "agg_index_same_dist_max": same["index"].max() if len(same) else None,
            "agg_wins": int((pv.finish == 1).sum()) if len(pv) else 0,
        })
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=1, help="対象にする n走前 (1〜4)")
    ap.add_argument("--all-targets", action="store_true", help="1〜4走前をすべて対象にして積み上げる")
    ap.add_argument("--raw", type=Path, default=BASE / "data" / "raw")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    races = pd.read_csv(a.raw / "races.csv", parse_dates=["date"])
    entries = pd.read_csv(a.raw / "entries.csv")
    runs = pd.read_csv(a.raw / "past_runs.csv", parse_dates=["run_date"])

    targets = range(1, MAX_RUNS) if a.all_targets else [a.target]
    df = pd.concat([build(k, races, entries, runs) for k in targets], ignore_index=True)
    out = a.out or BASE / "data" / "processed" / (
        "analysis_all_targets.csv" if a.all_targets else f"analysis_target{a.target}.csv")
    df.to_csv(out, index=False, encoding="utf-8-sig")  # Excelで文字化けしないようBOM付き
    usable = df["tgt_index"].notna() & (df["agg_n_prev_with_index"] > 0)
    print(f"{out}: {len(df)}行 (目的変数と説明側の指数がそろう行: {usable.sum()})")


if __name__ == "__main__":
    main()
