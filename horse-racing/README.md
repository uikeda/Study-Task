# 競馬予想: 次走の指数予測

出馬表の画像（指数つき馬柱）を書き起こしたCSVから、「直前4走の成績 → 次の走の指数」を学習して、馬柱のレースでの指数を予測する。

## 学習と予測の対応

説明側は常に「対象走の直前4走」で、学習と予測で列の意味がそろうようにしている。

| | 対象走（tgt_） | 説明側（prev1〜4） |
|---|---|---|
| 学習（`--all-targets`） | 1〜4走前のそれぞれ | その直前の最大4走 |
| 予測（`--predict`） | 馬柱のレース | 1〜4走前 |

5走前は、1走前を対象走にしたときの説明側（prev4）としてだけ使う。

## ファイル

| ファイル | 1行の単位 | 内容 |
|---|---|---|
| `data/raw/races.csv` | 1レース | 馬柱のレースの日付・競馬場・芝ダ・距離（予測時の対象走の条件） |
| `data/raw/entries.csv` | 1頭 | 馬名・性・馬齢 |
| `data/raw/past_runs.csv` | 1頭の1走 | 5走前〜1走前の各走（縦持ち） |
| `data/processed/train.csv` | 1頭×対象走 | 学習用（重複除去済み） |
| `data/processed/predict.csv` | 1頭 | 予測用（馬柱のレースが対象走、`tgt_index` は空） |
| `data/processed/predictions.csv` | 1頭 | 予測した指数とレース内順位 |

画像を書き起こすのは `data/raw/` の3ファイルだけです。`processed/` はスクリプトで生成します。

```
pip install -r requirements.txt
python scripts/validate.py                      # 書き起こしミスの検出
python scripts/build_analysis.py --all-targets  # train.csv
python scripts/build_analysis.py --predict      # predict.csv
python scripts/train.py                         # 学習・評価・予測
```

### 重複除去
同じ馬が複数の馬柱に載ると、同じ走が別の馬柱から何度も対象走になる。「馬名 × 対象走の日付」が同じ行は、説明側の走が最も多い1行だけ残す。

### 評価
対象走の日付で時系列に分割し、新しい側20%で評価する。次の単純な予測（ベースライン）と誤差（MAE・RMSE）を比べ、これに勝てないモデルは使わない。
- 直前走の指数
- 過去4走の平均・最大
- 同距離の平均

## 列の定義（raw）

### races.csv
- `race_id`: `日付_場所_R`（例 `20230910_阪神_11`）
- `race_date / race_venue / race_surface / race_distance`: 馬柱のレースの日付・競馬場・芝ダ・距離

### entries.csv
- `age`: 馬柱時点の馬齢（各走の時点の馬齢は年の差から逆算する）

### past_runs.csv
- `runs_ago`: n走前（1 = 1走前）
- `finish`: 着順。中止などは空にして、理由を `finish_note` に書く
- `finish_note`: `海外`（香港など。指数なし）、`中止` など
- `index`: 指数（大きい数字）
- `l3_chase`: L3追走指数（右上の数字）
- `l3`: L3指数（右下の数字）

## 列の定義（train.csv / predict.csv）
- `tgt_*`: 対象走。**`tgt_index` が目的変数**。`tgt_finish / tgt_l3_chase / tgt_l3` も対象走の結果なので、説明変数には使わない
- `tgt_date / tgt_month / tgt_venue / tgt_surface / tgt_distance / tgt_age`: 対象走の条件。レース前に分かるので説明変数に使う
- `prevN_*`: 対象走の N 走前（対象 = 1走前なら prev1 = 2走前、対象 = 馬柱のレースなら prev1 = 1走前）
  - `days_before`: 対象走との間隔（日）
  - `dist_diff`: 対象走の距離 − その走の距離
  - `same_venue / same_surface_dist`: 対象走と同じ競馬場か / 同じ芝ダ・距離か
- `agg_*`: prev 全体の集計（平均・最大・最小、同距離での平均・最大、勝利数）

## 意図的に記録していない情報
学習の目的変数（1走前などの指数）より後の情報や、それを含む集計値は、リーク（答えの混入）になるため記録しない。
- 馬柱のヘッダーの各平均値・レコード指数、斤量・騎手（指数は斤量補正済み）
- 近10走Best3平均値と、それにもとづく指/追/L3ランク
- 近10走最大値（1走前の値が含まれ得る）

## 画像に含まれない情報
- **馬場状態（良・稍重など）**: 馬柱に表示がない。指数は馬場の速さで補正済みの値なので、ある程度は吸収されている
- **クラス・頭数・枠・人気・オッズ**: 表示がない
- 6〜10走前の個別の走: 画像には「近10走最大値」として集約された値しかない（上記のとおり記録しない）
