"""把 docs/walkthrough/WALKTHROUGH.md 排版成 PDF。

依赖：pandoc、Node.js 的 playwright（带 Chromium），以及系统里装好的
Noto Sans CJK SC / Noto Serif CJK SC 字体。

    python tools/walkthrough/diagrams.py
    python tools/walkthrough/build_pdf.py
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "walkthrough" / "WALKTHROUGH.md"
HTML = ROOT / "docs" / "walkthrough" / "walkthrough.html"
PDF = ROOT / "docs" / "walkthrough" / "幽魂之境中文攻略.pdf"
CSS = Path(__file__).with_name("style.css")
DOCS_URL = "https://github.com/jyh9521/Realms-of-the-Haunting-CN/blob/main/docs/"

JS = r"""
const {chromium} = require('playwright');
(async () => {
  const [html, pdf] = process.argv.slice(1);
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto('file://' + html, {waitUntil: 'networkidle'});
  await p.pdf({path: pdf, format: 'A4', printBackground: true, outline: true, tagged: true,
    displayHeaderFooter: true,
    headerTemplate: '<span></span>',
    footerTemplate: '<div style="width:100%;font-size:8px;color:#8a8178;text-align:center;font-family:Noto Sans CJK SC">《幽魂之境》中文攻略 · <span class="pageNumber"></span></div>',
    margin: {top: '18mm', bottom: '18mm', left: '18mm', right: '18mm'}});
  await b.close();
})();
"""


def ascii_ids(path):
    """中文锚点在部分 PDF 阅读器里跳转失败，统一换成 sec-N。"""
    html = path.read_text(encoding="utf-8")
    ids = {}
    for m in re.finditer(r'id="([^"]+)"', html):
        if m.group(1) not in ids and not m.group(1).isascii():
            ids[m.group(1)] = f"sec-{len(ids) + 1}"
    for old, new in ids.items():
        html = html.replace(f'id="{old}"', f'id="{new}"').replace(f'href="#{old}"', f'href="#{new}"')
    # 相对链接在 PDF 里会变成本机路径，换成仓库地址
    html = html.replace('href="../', f'href="{DOCS_URL}')
    path.write_text(html, encoding="utf-8")


def main():
    subprocess.run([
        "pandoc", str(SRC), "-o", str(HTML), "--standalone", "--embed-resources",
        "--toc", "--toc-depth=1", "--css", str(CSS), "--metadata", "lang=zh-CN",
        "--resource-path", str(SRC.parent),
    ], check=True)
    ascii_ids(HTML)
    subprocess.run(["node", "-e", JS, str(HTML), str(PDF)], check=True)
    HTML.unlink()
    print(PDF)


if __name__ == "__main__":
    sys.exit(main())
