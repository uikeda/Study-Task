"""文字コードが壊れた (ToUnicode が空の) PDF の CID → 文字 対応表を作る。
同じフォントで正常にテキスト抽出できる参照PDFと、埋め込みフォントのグリフ輪郭を完全一致で照合する。
usage: python outline_map.py <参照PDF> <参照PDFの refuni.json> <壊れたPDF> <出力 cidmap.json>
"""
import io, sys, json, hashlib, re, collections
import pypdf
from fontTools.ttLib import TTFont
REF_PDF, REF_UNI, BAD_PDF, OUT = sys.argv[1:5]
def fonts(path):
    r=pypdf.PdfReader(path); seen={}
    for p in r.pages:
        for k,v in (p['/Resources'].get('/Font') or {}).items():
            v=v.get_object(); name=str(v['/BaseFont'])
            if name in seen or '/DescendantFonts' not in v: continue
            d=v['/DescendantFonts'][0].get_object(); fd=d['/FontDescriptor'].get_object()
            if '/FontFile2' not in fd: continue
            tt=TTFont(io.BytesIO(fd['/FontFile2'].get_object().get_data()))
            c2g=d.get('/CIDToGIDMap'); c2g=c2g.get_object().get_data() if c2g is not None and not isinstance(c2g.get_object(), pypdf.generic.NameObject) else None
            tu={}
            if '/ToUnicode' in v:
                data=v['/ToUnicode'].get_object().get_data().decode('latin1')
                for blk in re.findall(r'beginbfchar(.*?)endbfchar', data, re.S):
                    for a,b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', blk):
                        tu[int(a,16)]=bytes.fromhex(b).decode('utf-16-be')
                for blk in re.findall(r'beginbfrange(.*?)endbfrange', data, re.S):
                    for a,b,c in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', blk):
                        s=int(c,16)
                        for i,cid in enumerate(range(int(a,16),int(b,16)+1)): tu[cid]=chr(s+i)
            seen[name]=(tt,c2g,tu)
    return seen
def ghash(tt, gid):
    glyf=tt['glyf']; order=tt.getGlyphOrder()
    if gid>=len(order): return None
    g=glyf[order[gid]]
    if g.numberOfContours==0: return 'empty'
    coords,ends,flags=g.getCoordinates(glyf)
    return hashlib.md5((str(list(coords))+str(list(ends))+str([f&1 for f in flags])).encode()).hexdigest()
def gid_of(c2g, cid):
    return cid if c2g is None else int.from_bytes(c2g[2*cid:2*cid+2],'big')
ref={}
UNI=json.load(open(REF_UNI))
for name,(tt,c2g,tu) in fonts(REF_PDF).items():
    if c2g is None: continue
    for cid in range(len(c2g)//2):
        gid=gid_of(c2g,cid)
        if gid==0: continue
        ch=UNI.get(name[1:],{}).get(str(cid))
        if not ch: continue
        h=ghash(tt,gid)
        if h and h!='empty': ref.setdefault(h,set()).add(ch)
print('ref glyphs', len(ref), 'ambiguous', sum(len(v)>1 for v in ref.values()))
out={}; miss=collections.Counter()
for name,(tt,c2g,tu) in fonts(BAD_PDF).items():
    n=len(tt.getGlyphOrder())
    for gid in range(n):
        cid=gid  # Identity
        h=ghash(tt,gid)
        if h in ref:
            out[f'{name[1:]}|(cid:{cid})']=sorted(ref[h])[0]
        elif h not in (None,'empty'):
            miss[name]+=1
print('mapped', len(out), 'missing', sum(miss.values()), dict(miss))
json.dump(out, open(OUT,'w'), ensure_ascii=False)
