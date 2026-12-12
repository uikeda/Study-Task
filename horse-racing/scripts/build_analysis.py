"""過去走データ(縦持ち)から「それ以前の4走 → 対象走の指数」の横持ちデータを作る。

学習と予測で列の意味をそろえるため、説明側は常に「対象走の直前4走」に固定する。
  学習用 (対象 = 1走前):   prev1〜4 = 2〜5走前 → tgt_index = 1走前の指数
  予測用 (対象 = 馬柱のレース): prev1〜4 = 1〜4走前 → tgt_index は空 (これを予測する)

使い方:
  python scripts/build_analysis.py                 # 学習用 (対象=1走前) → train.csv
  python scripts/build_analysis.py --all-targets   # 学習用 (対象=1〜4走前を積み上げ・重複除去) → train.csv
  python scripts/build_analysis.py --predict       # 予測用 (対象=馬柱のレース) → predict.csv

列の命名:
  tgt_*   対象走。tgt_index が目的変数。tgt_finish/tgt_l3_chase/tgt_l3 は対象走の結果なので説明変数に使わない
  prevN_* 対象走の N 走前
  agg_*   prev1〜4 の集計
  card_*  同じ馬柱 (同じ対象位置) の馬たちの水準
"""
import argparse
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
RUN_COLS = ["run_date", "run_venue", "run_surface", "run_distance", "finish", "finish_note", "index", "l3_chase", "l3"]
MAX_RUNS = 5  # 馬柱に載る過去走の数
N_PREV = 4    # 説明側に使う走数 (学習・予測で共通)


def load(raw: Path):
    races = pd.read_csv(raw / "races.csv", parse_dates=["race_date"])
    entries = pd.read_csv(raw / "entries.csv").merge(races, on="race_id")
    runs = pd.read_csv(raw / "past_runs.csv", parse_dates=["run_date"])
    runs = unify_same_run(runs, entries)
    # 馬柱のレース自体を runs_ago=0 の走として加える (指数などは空)
    cur = entries.rename(columns={"race_date": "run_date", "race_venue": "run_venue",
                                  "race_surface": "run_surface", "race_distance": "run_distance"})
    cur = cur[["race_id", "horse_no", "run_date", "run_venue", "run_surface", "run_distance"]].assign(runs_ago=0)
    runs = pd.concat([runs, cur], ignore_index=True)
    return entries, runs


INDEX_COLS = ["index", "l3_chase", "l3"]


def unify_same_run(runs, entries):
    """同じ馬の同じ走 (馬名 × 走の日付) が複数の馬柱に載るとき、指数類を1つの値にそろえる。

    同じ走でも馬柱ごとに指数が1〜2ずれることがある (着順は常に一致するので、指数の再計算とみられる)。
    最も新しい馬柱の値を採る。予測時の説明側は最新の馬柱の値なので、学習と予測で値の版がそろう。
    """
    key = entries[["race_id", "horse_no", "horse_name", "race_date"]]
    r = runs.merge(key, on=["race_id", "horse_no"], how="left")
    latest = (r.sort_values(["race_date", "race_id"])
              .groupby(["horse_name", "run_date"])[INDEX_COLS].last(skipna=False))
    r = r.drop(columns=INDEX_COLS).merge(latest, left_on=["horse_name", "run_date"], right_index=True, how="left")
    return r[runs.columns]


def build(target: int, entries, runs) -> pd.DataFrame:
    rows = []
    for (rid, no), g in runs.groupby(["race_id", "horse_no"]):
        g = g.set_index("runs_ago")
        if target not in g.index:
            continue
        t = g.loc[target]
        ent = entries[(entries.race_id == rid) & (entries.horse_no == no)].iloc[0]
        row = {
            "race_id": rid,
            "horse_no": no,
            "horse_name": ent.horse_name,
            "sex": ent.sex,
            "target_runs_ago": target,
            # 馬齢は1月1日に加算されるので年の差で戻せる
            "tgt_age": ent.age - (ent.race_date.year - t.run_date.year),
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
        for j in range(1, N_PREV + 1):
            k = target + j
            p = f"prev{j}_"
            r = g.loc[k] if k in g.index else None
            if r is not None:
                prev.append(r)
            for c in RUN_COLS:
                v = None if r is None else r[c]
                row[p + c.replace("run_", "")] = v.date() if (c == "run_date" and r is not None) else v
            row[p + "days_before"] = None if r is None else (t.run_date - r.run_date).days
            row[p + "dist_diff"] = None if r is None else t.run_distance - r.run_distance
            row[p + "same_venue"] = None if r is None else int(r.run_venue == t.run_venue)
            row[p + "same_surface_dist"] = None if r is None else int(
                r.run_surface == t.run_surface and r.run_distance == t.run_distance)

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
    df = pd.DataFrame(rows)
    if len(df):
        # 出馬表の水準: 同じ馬柱の馬たちの「4走最大」の中央値と、それに対する自馬の位置。
        # 学習データは重賞級の馬柱に偏っているため、これが無いと下級条件の馬を高く見積もる (平均への回帰先がずれる)
        df["card_level"] = df.groupby("race_id")["agg_index_max"].transform("median")
        df["card_rel"] = df["agg_index_max"] - df["card_level"]
    return df


def dedup(df: pd.DataFrame) -> pd.DataFrame:
    """同じ馬の同じ走が複数の馬柱から作られた行を1行にする。

    過去走の情報が多い行 (= 古い馬柱で対象走がより直近側にあった行) を残す。
    馬の識別は馬名で行う (JRAでは現役中の同名馬はいない)。
    """
    df = df.sort_values(["agg_n_prev", "target_runs_ago"], ascending=[False, True])
    out = df.drop_duplicates(subset=["horse_name", "tgt_date"], keep="first")
    return out.sort_values(["tgt_date", "horse_name"]).reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--target", type=int, default=1, help="対象にする n走前 (1〜4)")
    mode.add_argument("--all-targets", action="store_true", help="1〜4走前をすべて対象にして積み上げる")
    mode.add_argument("--predict", action="store_true", help="馬柱のレースを対象にした予測用データを作る")
    ap.add_argument("--raw", type=Path, default=BASE / "data" / "raw")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    entries, runs = load(a.raw)
    processed = BASE / "data" / "processed"
    processed.mkdir(parents=True, exist_ok=True)

    if a.predict:
        # レース条件が読めなかった馬柱 (ヘッダー欠け、"不明" で記録) は対象走の特徴量が作れないので除く
        known = entries.race_surface != "不明"
        df = build(0, entries[known], runs[runs.race_id.isin(entries.loc[known, "race_id"])])
        out = a.out or processed / "predict.csv"
    else:
        targets = range(1, MAX_RUNS) if a.all_targets else [a.target]
        df = pd.concat([build(k, entries, runs) for k in targets], ignore_index=True)
        before = len(df)
        df = dedup(df)
        print(f"重複除去: {before}行 → {len(df)}行")
        out = a.out or processed / "train.csv"

    df.to_csv(out, index=False, encoding="utf-8-sig")  # Excelで文字化けしないようBOM付き
    usable = df["tgt_index"].notna() & (df["agg_n_prev_with_index"] > 0)
    print(f"{out}: {len(df)}行 (目的変数と説明側の指数がそろう行: {usable.sum()})")


if __name__ == "__main__":
    main()
