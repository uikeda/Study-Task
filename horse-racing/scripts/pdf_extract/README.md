# L3指数出馬表PDF の自動抽出

画像からの目視書き起こしの代わりに、PDFのテキスト層から `data/transcribe` 形式を直接作る。

1. テキスト抽出できるPDF:
   `python parse_pdf.py <pdf> <出力dir> <接頭辞>`
2. 日本語が文字化けするPDF (ToUnicode が空、例: 11/08 分):
   ```
   python refuni.py <正常なPDF> ref.json
   python outline_map.py <正常なPDF> ref.json <壊れたPDF> cidmap.json
   python parse_pdf.py <壊れたPDF> <出力dir> <接頭辞> cidmap.json
   ```
   埋め込みフォントのグリフ輪郭を正常なPDFと完全一致で照合するので、推測は入らない。
   参照PDFに無い字形は "�" になる (11/08 では京都4Rの「４」1文字のみで、parse_pdf.py 内で補正)。

注意: 出馬表の指数は「今回の斤量での補正値」なので、同じ過去走でも馬柱が違うと値が数ポイントずれる。
11R の後ろに付く詳細ページ (日付・レース名…の表) は読み飛ばす。
