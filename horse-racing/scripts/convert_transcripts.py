"""data/transcribe/*.txt (画像から目で書き起こした簡易形式) を data/raw の CSV に変換する。

書式 (1ページ = 1ファイル):
  R <レース日 YYYY-MM-DD> <競馬場> <R番号> <芝/ダ> <距離>
  H <馬番> <馬名> <性> <馬齢>
  <n走前> <日付 YYMMDD> <競馬場> <芝ダ+距離> <着順> <指数> <L3追走> <L3>
指数などが無い場合は "-"。着順が数字でない場合 (除外・中止・取消など) はその語を書く。
過去走の行が無い n走前 は出走歴なし。

既存の CSV (サンプル) は残し、同じ race_id の行だけ置き換える。
"""
import csv
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
TRANS = BASE / "data" / "transcribe"
RAW = BASE / "data" / "raw"

JRA = {"札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"}


def parse(path: Path):
    race, entries, runs = None, [], []
    horse = None
    for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        t = line.split()
        if not t:
            continue
        try:
            if t[0] == "R":
                date, venue, rno, surf, dist = t[1:6]
                race = dict(race_id=f"{date.replace('-', '')}_{venue}_{int(rno)}", race_date=date,
                            race_venue=venue, race_surface=surf, race_distance=int(dist))
            elif t[0] == "H":
                no, name, sex, age = t[1:5]
                horse = int(no)
                entries.append(dict(race_id=race["race_id"], horse_no=horse, horse_name=name, sex=sex, age=int(age)))
            else:
                ra, d, venue, sd, fin, idx, l3c, l3 = t
                note = ""
                if not fin.isdigit():
                    note, fin = fin, ""
                if idx == "-" and not note:
                    note = "地方" if venue not in JRA and venue != "海外" else ("海外" if venue == "海外" else "指数なし")
                runs.append(dict(race_id=race["race_id"], horse_no=horse, runs_ago=int(ra),
                                 run_date=f"20{d[:2]}-{d[2:4]}-{d[4:]}", run_venue=venue,
                                 run_surface=sd[0], run_distance=int(sd[1:]), finish=fin, finish_note=note,
                                 index="" if idx == "-" else int(idx),
                                 l3_chase="" if l3c == "-" else int(l3c), l3="" if l3 == "-" else int(l3)))
        except Exception as e:
            sys.exit(f"{path.name}:{ln}: 読めない行 '{line}' ({e})")
    return race, entries, runs


def merge(path: Path, new_rows, ids, fields):
    old = list(csv.DictReader(path.open(encoding="utf-8"))) if path.exists() else []
    keep = [r for r in old if r["race_id"] not in ids]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(keep + new_rows)


def main():
    races, entries, runs = [], [], []
    for p in sorted(TRANS.glob("*.txt")):
        r, e, ru = parse(p)
        if r["race_id"] in {x["race_id"] for x in races}:
            # 同じレースが2ページにまたがる場合 (19頭目以降の続きページ) は追加する。
            # 馬番が既存と重なるなら、別PDFに入っていた同じ出馬表なので読み飛ばす。
            seen = {x["horse_no"] for x in entries if x["race_id"] == r["race_id"]}
            if seen & {x["horse_no"] for x in e}:
                print(f"重複ページのため読み飛ばし: {p.name} ({r['race_id']})")
                continue
        else:
            races.append(r)
        entries += e
        runs += ru
    ids = {r["race_id"] for r in races}
    merge(RAW / "races.csv", races, ids, ["race_id", "race_date", "race_venue", "race_surface", "race_distance"])
    merge(RAW / "entries.csv", entries, ids, ["race_id", "horse_no", "horse_name", "sex", "age"])
    merge(RAW / "past_runs.csv", runs, ids, ["race_id", "horse_no", "runs_ago", "run_date", "run_venue", "run_surface",
                                             "run_distance", "finish", "finish_note", "index", "l3_chase", "l3"])
    print(f"{len(races)}レース / {len(entries)}頭 / {len(runs)}走 を data/raw に反映")


if __name__ == "__main__":
    main()
