"""train.py の結果の検証: 補正済みベースライン・線形モデル・定数予測との比較、出馬表単位ブートストラップ、出馬表ランダム分割。
使い方: python scripts/build_analysis.py --all-targets && python scripts/check_model.py
"""
import sys
sys.path.insert(0, '__import__("os").path.dirname(__import__("os").path.abspath(__file__))')
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.linear_model import QuantileRegressor
import train as T

df = pd.read_csv(T.PROC / "train.csv")
df = df[df["tgt_index"].notna() & (df["agg_n_prev_with_index"] > 0)]
df = df.sort_values("tgt_date").reset_index(drop=True)
cols, cats = T.feature_columns(df)
categories = {c: sorted(df[c].dropna().unique()) for c in cats}

def fit_lgb(tr):
    params = dict(objective="regression_l1", learning_rate=0.03, num_leaves=15,
                  min_child_samples=max(5, min(50, len(tr)//20)), feature_fraction=0.8,
                  bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=0)
    X = T.prepare(tr, cols, cats, categories); n_val = max(1, len(tr)//5)
    m = lgb.train(params, lgb.Dataset(X.iloc[:-n_val], tr.tgt_index.iloc[:-n_val], categorical_feature=cats),
                  2000, valid_sets=[lgb.Dataset(X.iloc[-n_val:], tr.tgt_index.iloc[-n_val:], categorical_feature=cats)],
                  callbacks=[lgb.early_stopping(100, verbose=False)])
    return lgb.train(params, lgb.Dataset(X, tr.tgt_index, categorical_feature=cats), max(m.best_iteration, 1))

def lin_feats(d):
    m = d.agg_index_mean
    return np.c_[m, d.agg_index_max, d.prev1_index.fillna(m), d.agg_index_same_dist_mean.fillna(m),
                 (d.tgt_surface == d.prev1_surface).astype(float)]

def evaluate(tr, te, label):
    y = te.tgt_index.values
    res = {}
    for name, p in T.baselines(te).items():
        bias = np.median((tr.tgt_index - T.baselines(tr)[name]).dropna())
        res[name] = np.abs(p.values - y).mean()
        res[name + " +補正"] = np.abs(p.values + bias - y).mean()
    q = QuantileRegressor(quantile=0.5, alpha=0, solver="highs").fit(lin_feats(tr), tr.tgt_index)
    res["線形(中央値回帰)"] = np.abs(q.predict(lin_feats(te)) - y).mean()
    pl = fit_lgb(tr).predict(T.prepare(te, cols, cats, categories))
    res["LightGBM"] = np.abs(pl - y).mean()
    print(f"\n[{label}] 学習{len(tr)} 検証{len(te)}")
    for k, v in res.items(): print(f"  {k:<24} MAE {v:5.2f}")
    return pl, q.predict(lin_feats(te))

# 1) 時系列分割 (train.py と同じ)
n_test = int(len(df)*0.2); tr, te = df.iloc[:-n_test], df.iloc[-n_test:]
pl, plin = evaluate(tr, te, "時系列 後ろ20%")
y = te.tgt_index.values
best_corr = te.agg_index_mean + np.median(tr.tgt_index - tr.agg_index_mean)
# 出馬表(race_id)単位のブートストラップで LightGBM - 補正済み平均 の差
rng = np.random.default_rng(0); ids = te.race_id.unique(); diffs = []; dl = []
e_l = np.abs(pl - y); e_b = np.abs(best_corr.values - y); e_lin = np.abs(plin - y)
for _ in range(2000):
    s = rng.choice(ids, len(ids)); idx = np.concatenate([np.where(te.race_id.values == i)[0] for i in s])
    diffs.append(e_l[idx].mean() - e_b[idx].mean()); dl.append(e_l[idx].mean() - e_lin[idx].mean())
print("  LightGBM − 補正済み4走平均: 差", round(e_l.mean()-e_b.mean(),2), "95%区間", np.percentile(diffs,[2.5,97.5]).round(2))
print("  LightGBM − 線形           : 差", round(e_l.mean()-e_lin.mean(),2), "95%区間", np.percentile(dl,[2.5,97.5]).round(2))
print("  検証に含まれる出馬表数:", len(ids))
# 対象走の馬場が出馬表のレースと違う(灰色) / 同じ で分けた誤差
card = pd.read_csv(T.BASE/'data/raw/races.csv').set_index('race_id').race_surface
same = (te.tgt_surface.values == te.race_id.map(card).values)
for lab, m in [("対象走=出馬表と同じ馬場", same), ("対象走=違う馬場", ~same)]:
    print(f"  {lab:<20} n={m.sum():3d}  LGB {e_l[m].mean():5.2f}  補正平均 {e_b[m].mean():5.2f}")

# 2) 出馬表単位のランダム分割 5回
for k in range(5):
    r = np.random.default_rng(k); ids = df.race_id.unique(); r.shuffle(ids)
    test_ids = set(ids[:6]); m = df.race_id.isin(test_ids)
    evaluate(df[~m], df[m], f"出馬表ランダム分割 seed{k}")

print("\n線形モデルの係数 (時系列分割の学習側)")
q = QuantileRegressor(quantile=0.5, alpha=0, solver="highs").fit(lin_feats(tr), tr.tgt_index)
for n, c in zip(["4走平均","4走最大","直前走","同距離平均","対象走と直前走の馬場一致"], q.coef_): print(f"  {n:<14} {c:6.3f}")
print("  切片", round(q.intercept_,2))
F = lin_feats(tr)[:, :4]; Ft = lin_feats(te)[:, :4]
q2 = QuantileRegressor(quantile=0.5, alpha=0, solver="highs").fit(F, tr.tgt_index)
print("  馬場一致を除いた線形 MAE", round(np.abs(q2.predict(Ft)-y).mean(),2))
print("  対象走と直前走の馬場が違う行:", int((te.tgt_surface!=te.prev1_surface).sum()), "/", len(te))
print("\n定数 (学習側の中央値) MAE", round(np.abs(np.median(tr.tgt_index)-y).mean(),2), " 中央値", np.median(tr.tgt_index))
print("検証の目的変数 標準偏差", round(y.std(),2), " 学習側", round(tr.tgt_index.std(),2))
