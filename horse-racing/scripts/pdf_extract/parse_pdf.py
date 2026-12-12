"""L3指数出馬表PDF (テキスト層あり) を transcribe 形式に変換する。
usage: python parse_pdf.py <pdf> <outdir> <prefix> [cidmap.json]
"""
import sys, json, re, unicodedata
import pdfplumber
pdf_path, outdir, prefix = sys.argv[1:4]
cmap = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else None
COLS = [(168, 236), (236, 304.5), (304.5, 373), (373, 441.5), (441.5, 510)]  # 5走前..1走前
JRA = "札幌 函館 福島 新潟 東京 中山 中京 京都 阪神 小倉".split()

def T(c):
    t = c["text"]
    if cmap is not None and t.startswith("(cid:"):
        t = cmap.get(c["fontname"] + "|" + t, "�")
    return unicodedata.normalize("NFKC", t)

def lines(chars, tol=1.5):
    out = []
    for c in sorted(chars, key=lambda c: (c["top"], c["x0"])):
        if out and abs(out[-1][0] - c["top"]) <= tol:
            out[-1][1].append(c)
        else:
            out.append([c["top"], [c]])
    return [(t, "".join(T(c) for c in sorted(cs, key=lambda c: c["x0"]))) for t, cs in out]

def page_to_text(p):
    chs = p.chars
    if "日付レース名" in "".join(T(c) for c in sorted([c for c in chs if 100 < c["top"] < 170], key=lambda c: (round(c["top"]), c["x0"]))):
        return None, "detail page"
    head = "".join(T(c) for c in sorted([c for c in chs if 10 < c["top"] < 24 and c["x0"] < 300], key=lambda c: c["x0"]))
    head = head.replace("0�R11:35", "04R11:35") if "京都" in head else head  # 11/08 京都4R: "４" の字形が参照PDFに無い
    m = re.match(r"(\d{4}-\d\d-\d\d)(\D+?)(\d+)R", head)
    if not m:
        return None, f"header? {head!r}"
    date, venue, rno = m.group(1), m.group(2), int(m.group(3))
    sd = "".join(T(c) for c in sorted([c for c in chs if 72 < c["top"] < 86 and c["x0"] < 70], key=lambda c: c["x0"]))
    m2 = re.match(r"(芝|ダ|障)(\d+)", sd)
    if not m2:
        return None, f"surface? {sd!r} {head}"
    out = [f"R {date} {venue} {rno} {m2.group(1)} {m2.group(2)}"]
    nums = sorted([c for c in chs if c["x0"] < 34 and c["top"] > 125 and c["size"] >= 10.5], key=lambda c: c["top"])
    rows = []  # merge 2-digit numbers
    for c in nums:
        if rows and abs(rows[-1][0] - c["top"]) < 2:
            rows[-1][1] += T(c)
        else:
            rows.append([c["top"], T(c)])
    warn = []
    for i, (top, no) in enumerate(rows):
        lo = top - 16
        hi = rows[i + 1][0] - 16 if i + 1 < len(rows) else top + 24
        band = [c for c in chs if lo <= c["top"] < hi]
        name = "".join(T(c) for c in sorted([c for c in band if 36 < c["x0"] < 150 and c["size"] >= 10.5 and c["top"] < top + 2], key=lambda c: c["x0"]))
        sexage = [c for c in band if 36 < c["x0"] < 60 and c["top"] > top + 2]
        sex = "".join(T(c) for c in sexage if c["size"] < 9.5 and not T(c).isdigit())
        age = "".join(T(c) for c in sorted(sexage, key=lambda c: c["x0"]) if T(c).isdigit())
        out.append(f"H {no} {name} {sex} {age}")
        for k, (x0, x1) in enumerate(COLS):
            cell = [c for c in band if x0 <= c["x0"] < x1]
            if not cell:
                continue
            s8 = [c for c in cell if c["size"] < 9]
            ls = [t for _, t in lines(s8)]
            if not ls:
                continue
            m = re.match(r"(\d{4})-(\d\d)-(\d\d)(.+)", ls[0])
            if not m:
                warn.append(f"{no} col{k} date? {ls}")
                continue
            ymd = m.group(1)[2:] + m.group(2) + m.group(3)
            ven = m.group(4)
            m3 = re.match(r"(芝|ダ|障|H)(\d+)", ls[1] if len(ls) > 1 else "")
            if not m3:
                warn.append(f"{no} col{k} surf? {ls}")
                continue
            surf = "障" if m3.group(1) in ("障", "H") else m3.group(1)
            rest = "".join(ls[2:]).replace("着", "")
            fin = re.sub(r"\D", "", rest)
            note = {"外": "除外", "消": "取消", "止": "中止"}
            for ch, nm in note.items():
                if ch in rest:
                    fin = nm
            if not fin:
                fin = "-"
                warn.append(f"{no} col{k} finish? {ls}")
            big = "".join(T(c) for c in sorted([c for c in cell if c["size"] >= 14], key=lambda c: c["x0"]))
            l3c = "".join(T(c) for c in sorted([c for c in cell if 9.5 <= c["size"] < 11], key=lambda c: c["x0"]))
            l3 = "".join(T(c) for c in sorted([c for c in cell if 11 <= c["size"] < 14], key=lambda c: c["x0"]))
            if fin in ("除外", "取消", "中止") or ven not in JRA or surf == "障":
                big, l3c, l3 = big or "-", l3c or "-", l3 or "-"
            if ven not in JRA and ven not in ("大井","川崎","船橋","浦和","門別","盛岡","水沢","金沢","笠松","名古","園田","姫路","高知","佐賀","帯広"):
                ven = "海外"
            vals = [v if re.fullmatch(r"-?\d+", v) else "-" for v in (big, l3c, l3)]
            if ven in JRA and surf != "障" and fin.isdigit() and vals[0] == "-":
                warn.append(f"{no} col{k} no index {ls} {big!r}")
            if vals[0] == "-99":
                vals = ["-", vals[1], "-"]
            if vals[2] == "-99":
                vals[2] = "-"
            out.append(f"{5 - k} {ymd} {ven} {surf}{m3.group(2)} {fin} {vals[0]} {vals[1]} {vals[2]}")
    return out, warn

pdf = pdfplumber.open(pdf_path)
for i, p in enumerate(pdf.pages):
    out, warn = page_to_text(p)
    if out is None:
        print(f"page {i}: SKIP {warn}")
        continue
    open(f"{outdir}/{prefix}-{i:03d}.txt", "w").write("\n".join(out) + "\n")
    for w in warn:
        print(f"page {i}: {w}")
