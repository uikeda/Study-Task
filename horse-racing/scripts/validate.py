"""書き起こしたCSVの整合性チェック。

使い方: python scripts/validate.py [data/raw]
エラー(ERROR)は書き起こしミスがほぼ確実なもの、WARNは確認推奨のもの。
"""
import sys
from pathlib import Path

import pandas as pd

raw = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "raw")
races = pd.read_csv(raw / "races.csv", parse_dates=["date"])
entries = pd.read_csv(raw / "entries.csv")
runs = pd.read_csv(raw / "past_runs.csv", parse_dates=["run_date"])

problems = []


def report(level, msg):
    problems.append((level, msg))


# 1. 出走表: 馬番の重複・欠番、ランクA〜Eの重複
for rid, g in entries.groupby("race_id"):
    nos = sorted(g["horse_no"])
    if nos != list(range(1, len(nos) + 1)):
        report("ERROR", f"{rid}: 馬番が連番でない {nos}")
    for col in ["rank_index", "rank_l3_chase", "rank_l3"]:
        v = g[col].dropna()
        if v.duplicated().any():
            report("ERROR", f"{rid}: {col} に同じランクが複数 {list(v)}")
        bad = set(v) - set("ABCDE")
        if bad:
            report("ERROR", f"{rid}: {col} に不正な値 {bad}")

# 2. 過去走: n走前の重複、日付の順序、当日より前か
merged = runs.merge(races[["race_id", "date"]], on="race_id")
for (rid, no), g in merged.groupby(["race_id", "horse_no"]):
    if g["runs_ago"].duplicated().any():
        report("ERROR", f"{rid} {no}番: runs_ago が重複")
    g = g.sort_values("runs_ago", ascending=False)
    if not g["run_date"].is_monotonic_increasing or g["run_date"].duplicated().any():
        report("ERROR", f"{rid} {no}番: 過去走の日付が古い順になっていない")
    if (g["run_date"] >= g["date"]).any():
        report("ERROR", f"{rid} {no}番: 当該レース日以降の過去走がある")

# 3. 指数が空なのに理由(海外/中止など)がない
miss = runs[runs["index"].isna() & runs["finish_note"].isna()]
for _, r in miss.iterrows():
    report("ERROR", f"{r.race_id} {r.horse_no}番 {r.runs_ago}走前: 指数が空で理由もない")

# 4. 近10走最大値 >= 近5走の最大値
for col, mcol in [("index", "max10_index"), ("l3_chase", "max10_l3_chase"), ("l3", "max10_l3")]:
    m5 = runs.groupby(["race_id", "horse_no"])[col].max().rename("m5").reset_index()
    chk = entries.merge(m5, on=["race_id", "horse_no"])
    for _, r in chk[chk["m5"] > chk[mcol]].iterrows():
        report("ERROR", f"{r.race_id} {r.horse_no}番: 近5走の{col}最大 {r.m5} > 近10走最大値 {r[mcol]}")

# 5. 同じレースに複数頭が出ていた場合: 着順の重複、着順と指数の逆転
key = ["run_date", "run_venue", "run_surface", "run_distance"]
for k, g in runs.dropna(subset=["finish"]).groupby(key):
    if len(g) < 2:
        continue
    label = "{} {} {}{}".format(k[0].date(), k[1], k[2], k[3])
    if g["finish"].duplicated().any():
        report("ERROR", f"同一レース {label}: 着順が重複 {list(g['finish'])}")
    g = g.dropna(subset=["index"]).sort_values("finish")
    if not g["index"].is_monotonic_decreasing:
        pairs = ", ".join(f"{int(f)}着={int(i)}" for f, i in zip(g["finish"], g["index"]))
        report("WARN", f"同一レース {label}: 着順と指数が逆転 ({pairs}) ※斤量補正で起こり得る")

if not problems:
    print("問題なし")
for level, msg in problems:
    print(f"[{level}] {msg}")
sys.exit(1 if any(l == "ERROR" for l, _ in problems) else 0)
