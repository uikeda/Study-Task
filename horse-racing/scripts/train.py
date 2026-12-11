"""次走の指数を予測するモデルを学習・評価し、予測用データに予測値をつける。

使い方:
  python scripts/build_analysis.py --all-targets
  python scripts/build_analysis.py --predict
  python scripts/train.py [--test-ratio 0.2]

評価は時系列分割: 対象走の日付が新しい側 test-ratio を検証に回す。
比較対象として、学習不要の単純な予測 (ベースライン) の誤差も出す。
モデルがベースラインに勝てなければ、そのモデルを使う意味はない。
"""
import argparse
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent.parent
PROC = BASE / "data" / "processed"

# 説明変数に使わない列 (識別子・対象走の結果・生の日付)
EXCLUDE = {
    "race_id", "horse_no", "horse_name", "target_runs_ago",
    "tgt_index", "tgt_finish", "tgt_finish_note", "tgt_l3_chase", "tgt_l3", "tgt_date",
}
CATEGORICAL_SUFFIX = ("_venue", "_surface", "_finish_note")


def feature_columns(df):
    cols = [c for c in df.columns if c not in EXCLUDE and not c.endswith("_date")]
    cats = [c for c in cols if c == "sex" or c.endswith(CATEGORICAL_SUFFIX)]
    return cols, cats


def prepare(df, cols, cats, categories=None):
    X = df[cols].copy()
    for c in cats:
        cat = categories[c] if categories else sorted(X[c].dropna().unique())
        # 学習時に無かった値 (新しい競馬場など) は欠損扱いにする
        X[c] = pd.Categorical(X[c].where(X[c].isin(cat)), categories=cat)
    return X


def baselines(df):
    prev1 = df["prev1_index"].fillna(df["agg_index_mean"])
    return {
        "直前走の指数": prev1,
        "過去4走の平均": df["agg_index_mean"],
        "過去4走の最大": df["agg_index_max"],
        "同距離の平均 (なければ全体平均)": df["agg_index_same_dist_mean"].fillna(df["agg_index_mean"]),
    }


def scores(y, pred):
    e = pred - y
    return f"MAE {np.abs(e).mean():5.2f}  RMSE {np.sqrt((e ** 2).mean()):5.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-ratio", type=float, default=0.2)
    a = ap.parse_args()

    df = pd.read_csv(PROC / "train.csv")
    df = df[df["tgt_index"].notna() & (df["agg_n_prev_with_index"] > 0)]
    df = df.sort_values("tgt_date").reset_index(drop=True)
    n_test = max(1, int(len(df) * a.test_ratio))
    tr, te = df.iloc[:-n_test], df.iloc[-n_test:]
    print(f"学習 {len(tr)}行 ({tr.tgt_date.min()}〜{tr.tgt_date.max()})")
    print(f"検証 {len(te)}行 ({te.tgt_date.min()}〜{te.tgt_date.max()})")
    if len(df) < 500:
        print(f"※ 行数 {len(df)} は少なすぎるため、以下の数値は動作確認にしかならない")

    cols, cats = feature_columns(df)
    categories = {c: sorted(df[c].dropna().unique()) for c in cats}
    Xtr, Xte = prepare(tr, cols, cats, categories), prepare(te, cols, cats, categories)

    params = dict(objective="regression_l1", learning_rate=0.03, num_leaves=15,
                  min_child_samples=max(5, min(50, len(tr) // 20)),
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1,
                  lambda_l2=1.0, verbose=-1, seed=0)
    # 学習データの末尾 (時系列で新しい側) で early stopping
    n_val = max(1, len(tr) // 5)
    dtr = lgb.Dataset(Xtr.iloc[:-n_val], tr.tgt_index.iloc[:-n_val], categorical_feature=cats)
    dva = lgb.Dataset(Xtr.iloc[-n_val:], tr.tgt_index.iloc[-n_val:], categorical_feature=cats)
    model = lgb.train(params, dtr, 2000, valid_sets=[dva],
                      callbacks=[lgb.early_stopping(100, verbose=False)])
    best_iter = max(model.best_iteration, 1)
    # 本番用は学習データ全体で同じ回数だけ学習し直す
    model = lgb.train(params, lgb.Dataset(Xtr, tr.tgt_index, categorical_feature=cats), best_iter)

    print("\n検証データでの誤差 (小さいほど良い)")
    for name, pred in baselines(te).items():
        print(f"  {name:<28} {scores(te.tgt_index, pred)}")
    print(f"  {'LightGBM':<28} {scores(te.tgt_index, model.predict(Xte))}")

    imp = pd.Series(model.feature_importance("gain"), index=cols).sort_values(ascending=False)
    print("\n重要度 上位15 (gain)")
    print(imp.head(15).round(1).to_string())

    # 予測用データがあれば、全データで学習し直したモデルで予測する
    pred_path = PROC / "predict.csv"
    if pred_path.exists():
        Xall = prepare(df, cols, cats, categories)
        final = lgb.train(params, lgb.Dataset(Xall, df.tgt_index, categorical_feature=cats), best_iter)
        p = pd.read_csv(pred_path)
        p["pred_index"] = final.predict(prepare(p, cols, cats, categories)).round(1)
        p["pred_rank"] = p.groupby("race_id")["pred_index"].rank(ascending=False, method="min").astype(int)
        out = PROC / "predictions.csv"
        p[["race_id", "horse_no", "horse_name", "pred_index", "pred_rank"]].sort_values(
            ["race_id", "pred_rank"]).to_csv(out, index=False, encoding="utf-8-sig")
        print(f"\n予測: {out}")


if __name__ == "__main__":
    main()
