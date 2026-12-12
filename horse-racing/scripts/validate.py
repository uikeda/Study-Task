"""書き起こしたCSVの整合性チェック。

使い方: python scripts/validate.py [data/raw]
エラー(ERROR)は書き起こしミスがほぼ確実なもの、WARNは確認推奨のもの。
"""
import sys
from pathlib import Path

import pandas as pd

raw = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "raw")
races = pd.read_csv(raw / "races.csv", parse_dates=["race_date"])
entries = pd.read_csv(raw / "entries.csv").merge(races, on="race_id", how="left")
runs = pd.read_csv(raw / "past_runs.csv", parse_dates=["run_date"])

problems = []


def report(level, msg):
    problems.append((level, msg))


# 0. 馬柱のレース条件がそろっているか
for rid in entries.loc[entries["race_date"].isna(), "race_id"].unique():
    report("ERROR", f"{rid}: races.csv に行がない")
for col in ["race_venue", "race_surface", "race_distance"]:
    for _, r in races[races[col].isna()].iterrows():
        report("ERROR", f"{r.race_id}: {col} が空")

# 1. 出走表: 馬番の重複・欠番
for rid, g in entries.groupby("race_id"):
    nos = sorted(g["horse_no"])
    if nos != list(range(1, len(nos) + 1)):
        report("ERROR", f"{rid}: 馬番が連番でない {nos}")

# 2. 過去走: n走前の重複、日付の順序、当日より前か
merged = runs.merge(entries[["race_id", "horse_no", "race_date"]], on=["race_id", "horse_no"])
for (rid, no), g in merged.groupby(["race_id", "horse_no"]):
    if g["runs_ago"].duplicated().any():
        report("ERROR", f"{rid} {no}番: runs_ago が重複")
    g = g.sort_values("runs_ago", ascending=False)
    if not g["run_date"].is_monotonic_increasing or g["run_date"].duplicated().any():
        report("ERROR", f"{rid} {no}番: 過去走の日付が古い順になっていない")
    if (g["run_date"] >= g["race_date"]).any():
        report("ERROR", f"{rid} {no}番: 当該レース日以降の過去走がある")

# 3. 指数が空なのに理由(海外/中止など)がない
miss = runs[runs["index"].isna() & runs["finish_note"].isna()]
for _, r in miss.iterrows():
    report("ERROR", f"{r.race_id} {r.horse_no}番 {r.runs_ago}走前: 指数が空で理由もない")

# 4. 同じ日・競馬場・距離の走 (同じレースの可能性が高い。ただし同日に同条件の別レースもある)
#    着順の重複と、上の着順の馬が5以上低い指数になっている逆転を警告する
key = ["run_date", "run_venue", "run_surface", "run_distance"]
# 同じ馬が複数の馬柱に載っている場合は1回だけ数える
uniq = runs.merge(entries[["race_id", "horse_no", "horse_name"]], on=["race_id", "horse_no"]) \
           .drop_duplicates(subset=["horse_name", "run_date"])
for k, g in uniq.dropna(subset=["finish"]).groupby(key):
    if len(g) < 2:
        continue
    label = "{} {} {}{}".format(k[0].date(), k[1], k[2], k[3])
    if g["finish"].duplicated().any():
        report("WARN", f"同日同条件 {label}: 着順が重複 {list(g['finish'])} (別レースなら問題なし)")
    g = g.dropna(subset=["index"]).sort_values("finish")
    worst = max((g["index"].iloc[j] - g["index"].iloc[i]
                 for i in range(len(g)) for j in range(i + 1, len(g))), default=0)
    if worst >= 5:
        pairs = ", ".join(f"{int(f)}着={int(i)}" for f, i in zip(g["finish"], g["index"]))
        report("WARN", f"同日同条件 {label}: 着順と指数が5以上逆転 ({pairs})")

if not problems:
    print("問題なし")
for level, msg in problems:
    print(f"[{level}] {msg}")
sys.exit(1 if any(l == "ERROR" for l, _ in problems) else 0)
