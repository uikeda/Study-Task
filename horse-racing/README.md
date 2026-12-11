# 競馬予想: データ整備

出馬表の画像（指数つき馬柱）を書き起こしたCSVと、「それ以前の走 → 対象走の指数」の関係を分析するための変換スクリプト。

## ファイル

| ファイル | 1行の単位 | 内容 |
|---|---|---|
| `data/raw/races.csv` | 1レース | 画像のヘッダー部（レース条件、レコード指数、Best3平均値、過去10年の平均） |
| `data/raw/entries.csv` | 1頭 | 馬名・性齢・斤量・騎手・ランク・近10走最大値 |
| `data/raw/past_runs.csv` | 1頭の1走 | 5走前〜1走前の各走（縦持ち） |
| `data/processed/analysis_target1.csv` | 1頭 | 目的変数 = 1走前の指数、説明側 = 2〜5走前（横持ち） |
| `data/processed/analysis_all_targets.csv` | 1頭×対象走 | 1〜4走前をそれぞれ対象にして積み上げたもの（サンプル数が約4倍になる） |

画像を書き起こすのは `data/raw/` の3ファイルだけです。`processed/` はスクリプトで生成します。

```
python scripts/validate.py        # 書き起こしミスの検出
python scripts/build_analysis.py  # analysis_target1.csv を生成
python scripts/build_analysis.py --all-targets
```

## 列の定義（raw）

### races.csv
- `race_id`: `日付_場所_R`（例 `20230910_阪神_11`）
- `record_index / record_l3_chase / record_l3`: 当該距離の2013年以降のレコード指数。数値は指数 / L3追走 / L3 の順
- `field_best3_*`: 近10走で各馬の指数Best3を取った全頭平均
- `hist_1st_* / hist_2nd_* / hist_3rd_*`: 過去10年の上位50%の平均指数（1着・2着・3着）

### entries.csv
- `rank_index / rank_l3_chase / rank_l3`: 馬名右の「指 / 追 / L3」ランク（A〜E、上位5頭のみ。それ以外は空）
- `max10_*`、`max10_*_cond`: 近10走最大値と、その条件（芝/ダ＋距離）

### past_runs.csv
- `runs_ago`: n走前（1 = 1走前）
- `finish`: 着順。中止などは空にして、理由を `finish_note` に書く
- `finish_note`: `海外`（香港など。指数なし）、`中止` など
- `index`: 指数（大きい数字）
- `l3_chase`: L3追走指数（右上の数字）
- `l3`: L3指数（右下の数字）

## 列の定義（processed）
- `tgt_*`: 対象走。**`tgt_index` が目的変数**。`tgt_finish / tgt_l3_chase / tgt_l3` も対象走の結果なので、説明変数には使わない
- `tgt_age`: 対象走時点の馬齢（今回の馬齢から年の差を引いた値）
- `prevN_*`: 対象走の N 走前（対象 = 1走前なら、prev1 = 2走前、prev4 = 5走前）
  - `days_before`: 対象走との間隔（日）
  - `dist_diff`: 対象走の距離 − その走の距離
  - `same_venue / same_surface_dist`: 対象走と同じ競馬場か / 同じ芝ダ・距離か
- `agg_*`: prev 全体の集計（平均・最大・最小、同距離での平均・最大、勝利数）

## 画像に含まれない情報
- **馬場状態（良・稍重など）**: 馬柱に表示がない。指数は馬場の速さで補正済みの値なので、ある程度は吸収されている
- **クラス・頭数・枠・人気・オッズ**: 表示がない
- 6〜10走前: 「近10走最大値」に集約された値しかない
