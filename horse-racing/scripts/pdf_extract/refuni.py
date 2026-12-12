"""参照PDFの各フォントについて CID → Unicode (pdfminer の Adobe-Japan1 対応) を書き出す。
usage: python refuni.py <参照PDF> <出力json>
"""
from pdfminer.pdfparser import PDFParser
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfinterp import PDFResourceManager
from pdfminer.pdftypes import resolve1
import json, sys
f=open(sys.argv[1],'rb'); doc=PDFDocument(PDFParser(f)); rm=PDFResourceManager()
out={}
for page in PDFPage.create_pages(doc):
    fonts=resolve1(resolve1(page.resources).get('Font',{}))
    for k,ref in fonts.items():
        spec=resolve1(ref); name=resolve1(spec['BaseFont']).name
        if name in out: continue
        font=rm.get_font(getattr(ref,'objid',None), spec)
        m={}
        for cid in range(0,65536):
            try:
                u=font.to_unichr(cid)
            except Exception:
                continue
            if u: m[cid]=u
        out[name]=m
        print(name, len(m), file=sys.stderr)
json.dump(out, open(sys.argv[2],'w'), ensure_ascii=False)
