"""次走の指数を予測するモデルを学習・評価し、予測用データに予測値をつける。

使い方:
  python scripts/build_analysis.py --all-targets
  python scripts/build_analysis.py --predict
  python scripts/train.py [--test-ratio 0.2]

評価は時系列分割: 対象走の日付が新しい側 test-ratio を検証に回す。
比較対象として、学習不要の単純な予測 (ベースライン) の誤差も出す。
モデルがベースラインに勝てなければ、そのモデルを使う意味はない。

予測に使うモデル (線形 + LightGBM 残差):
  1. 4走平均・最大・直前走・同距離平均・出馬表の水準 (card_level) とその交互作用で、
     線形の中央値回帰を当てる (基準予測)
  2. LightGBM は「実績 − 基準予測」を学習し、基準予測に足す
LightGBM 単体は学習データに少ない低い指数へ外挿できず、下級の馬柱で指数を高く見積もる
(学習データの大半が上位の馬柱のため)。線形の基準を置くとこのずれが小さくなる。
"""
import argparse
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import QuantileRegressor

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


def linear_features(df):
    """基準予測 (線形の中央値回帰) の説明変数。欠けている値は4走平均で埋める。"""
    m = df["agg_index_mean"]
    level = df["card_level"].fillna(m)
    mx = df["agg_index_max"]
    return np.c_[
        m, mx, df["prev1_index"].fillna(m), df["agg_index_same_dist_mean"].fillna(m), level,
        # 出馬表の水準が高いほど、馬柱内の相対位置 (4走最大 − 水準) の効き方を変えられるようにする
        (mx - level) * (level - 75) / 10,
        df["agg_n_prev_with_index"],
    ]


class LinearPlusLGB:
    """線形の中央値回帰を基準にして、LightGBM で残差を学習する。"""

    def __init__(self, cols, cats, categories, params):
        self.cols, self.cats, self.categories, self.params = cols, cats, categories, params

    def _base(self, df):
        b = self.lin.predict(np.nan_to_num(linear_features(df)))
        # 説明側の指数が1つもない行は線形が使えないので、学習データの中央値を基準にする
        return np.where(df["agg_index_mean"].isna(), self.fallback, b)

    def fit(self, df, n_iter=None):
        """n_iter が無ければ、学習データの末尾 (時系列で新しい側) で early stopping して回数を決める。"""
        y = df["tgt_index"]
        self.fallback = float(y.median())
        self.lin = QuantileRegressor(quantile=0.5, alpha=0, solver="highs").fit(linear_features(df), y)
        resid = y - self._base(df)
        X = prepare(df, self.cols, self.cats, self.categories)
        if n_iter is None:
            n_val = max(1, len(df) // 5)
            dtr = lgb.Dataset(X.iloc[:-n_val], resid.iloc[:-n_val], categorical_feature=self.cats)
            dva = lgb.Dataset(X.iloc[-n_val:], resid.iloc[-n_val:], categorical_feature=self.cats)
            m = lgb.train(self.params, dtr, 2000, valid_sets=[dva],
                          callbacks=[lgb.early_stopping(100, verbose=False)])
            n_iter = max(m.best_iteration, 1)
        self.n_iter = n_iter
        self.lgb = lgb.train(self.params, lgb.Dataset(X, resid, categorical_feature=self.cats), n_iter)
        return self

    def predict(self, df):
        return self._base(df) + self.lgb.predict(prepare(df, self.cols, self.cats, self.categories))


def class_table(te, preds):
    """出馬表の水準 (card_level) 別の偏り (予測 − 実績の平均) と MAE。"""
    cls = pd.cut(te["card_level"], [-np.inf, 65, 75, 83, np.inf], labels=["~65", "65-75", "75-83", "83~"])
    rows = {}
    for name, p in preds.items():
        e = pd.Series(np.asarray(p) - te["tgt_index"].values, index=te.index)
        g = e.groupby(cls, observed=False)
        rows[(name, "偏り")] = g.mean()
        rows[(name, "MAE")] = g.apply(lambda x: x.abs().mean())
    return pd.DataFrame(rows).T.round(2), cls.value_counts(sort=False)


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

    # 比較用: LightGBM 単体 (以前のモデル)
    n_val = max(1, len(tr) // 5)
    dtr = lgb.Dataset(Xtr.iloc[:-n_val], tr.tgt_index.iloc[:-n_val], categorical_feature=cats)
    dva = lgb.Dataset(Xtr.iloc[-n_val:], tr.tgt_index.iloc[-n_val:], categorical_feature=cats)
    m = lgb.train(params, dtr, 2000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
    lgb_only = lgb.train(params, lgb.Dataset(Xtr, tr.tgt_index, categorical_feature=cats), max(m.best_iteration, 1))

    # 予測に使うモデル: 線形 + LightGBM 残差
    model = LinearPlusLGB(cols, cats, categories, params).fit(tr)

    preds = {"LightGBM 単体": lgb_only.predict(Xte), "線形 + LightGBM残差": model.predict(te)}
    print("\n検証データでの誤差 (小さいほど良い)")
    for name, pred in baselines(te).items():
        print(f"  {name:<28} {scores(te.tgt_index, pred)}")
    print(f"  {'線形のみ (基準予測)':<28} {scores(te.tgt_index, model._base(te))}")
    for name, pred in preds.items():
        print(f"  {name:<28} {scores(te.tgt_index, pred)}")

    t, n = class_table(te, preds)
    print("\n出馬表の水準 (card_level) 別: 偏り = 予測 − 実績 の平均 (正 = 高く見積もり)")
    print(t.to_string())
    print("  行数:", n.to_dict())

    imp = pd.Series(model.lgb.feature_importance("gain"), index=cols).sort_values(ascending=False)
    print("\n残差 LightGBM の重要度 上位15 (gain)")
    print(imp.head(15).round(1).to_string())

    # 予測用データがあれば、全データで学習し直したモデルで予測する
    pred_path = PROC / "predict.csv"
    if pred_path.exists():
        final = LinearPlusLGB(cols, cats, categories, params).fit(df, n_iter=model.n_iter)
        p = pd.read_csv(pred_path)
        p["pred_index"] = final.predict(p).round(1)
        p["pred_rank"] = p.groupby("race_id")["pred_index"].rank(ascending=False, method="min").astype(int)
        out = PROC / "predictions.csv"
        p[["race_id", "horse_no", "horse_name", "pred_index", "pred_rank"]].sort_values(
            ["race_id", "pred_rank"]).to_csv(out, index=False, encoding="utf-8-sig")
        print(f"\n予測: {out}")


if __name__ == "__main__":
    main()
