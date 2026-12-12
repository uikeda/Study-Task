"""予測指数に検証残差を加えたモンテカルロで勝率・3着内率を出す。

usage: python scripts/simulate.py <race_id> [N]

- 誤差は時系列検証(後ろ20%)の残差から復元抽出する。
- 指数付き過去走の数 (agg_n_prev_with_index: 1-2 / 3 / 4) ごとに残差を分け、
  過去走が少ない馬ほど広いノイズを使う。
- 馬ごとの誤差は独立と仮定 (同じレースの馬場・展開による共通の振れは無視)。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd, lightgbm as lgb
import train as T

race_id = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 200000

df = pd.read_csv(T.PROC / "train.csv")
df = df[df.tgt_index.notna() & (df.agg_n_prev_with_index > 0)].sort_values("tgt_date").reset_index(drop=True)
cols, cats = T.feature_columns(df)
C = {c: sorted(df[c].dropna().unique()) for c in cats}
pr = dict(objective="regression_l1", learning_rate=0.03, num_leaves=15, min_child_samples=50,
          feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=0)

def grp(n):
    return np.where(n <= 2, 0, np.where(n == 3, 1, 2))

n = int(len(df) * .8); tr, va = df.iloc[:n], df.iloc[n:]
m = lgb.train(pr, lgb.Dataset(T.prepare(tr, cols, cats, C), tr.tgt_index, categorical_feature=cats), 600)
res = (va.tgt_index - m.predict(T.prepare(va, cols, cats, C))).values
res = res - np.median(res)  # 全馬共通の偏りは順位に影響しない
g = grp(va.agg_n_prev_with_index.values)
pools = [res[g == k] for k in range(3)]
for k, lab in enumerate(["過去走1-2", "過去走3", "過去走4"]):
    print(f"残差SD {lab}: {pools[k].std():.1f} (n={len(pools[k])})")

full = lgb.train(pr, lgb.Dataset(T.prepare(df, cols, cats, C), df.tgt_index, categorical_feature=cats), 600)
p = pd.read_csv(T.PROC / "predict.csv")
p = p[p.race_id == race_id].sort_values("horse_no").reset_index(drop=True)
if p.empty:
    sys.exit(f"race_id {race_id} が predict.csv にない")
mu = full.predict(T.prepare(p, cols, cats, C))
hg = grp(p.agg_n_prev_with_index.fillna(0).values)

rng = np.random.default_rng(0)
sim = np.empty((N, len(p)))
for i in range(len(p)):
    sim[:, i] = mu[i] + rng.choice(pools[hg[i]], N)
rank = (-sim).argsort(1).argsort(1)  # 0 = 1着
out = pd.DataFrame({
    "馬番": p.horse_no, "馬名": p.horse_name, "予測指数": mu.round(1),
    "過去走数": p.agg_n_prev_with_index.fillna(0).astype(int),
    "勝率": (rank == 0).mean(0), "連対率": (rank <= 1).mean(0), "3着内率": (rank <= 2).mean(0),
})
out["単勝換算"] = (1 / out.勝率).round(1)
out = out.sort_values("勝率", ascending=False)
pd.set_option("display.width", 200)
print(out.to_string(index=False, formatters={c: "{:.1%}".format for c in ["勝率", "連対率", "3着内率"]}))
