#!/usr/bin/env python3
"""Embed local images and PDFs into the HTML pages of a rendered site.

StatiCrypt only encrypts .html files; anything else in _site/ would be
published as a plain, directly downloadable file. This rewrites every page so
its images and PDFs live inside the HTML (and so get encrypted with it), then
deletes the original files.

  - images: src/href attributes become data: URIs; listing thumbnails get a
            copy scaled down to THUMB_PX (with macOS sips), so the front page
            does not carry every post's full-size image
  - PDFs:   the bytes are embedded once per page and turned into a blob: URL
            at load time, which <object data> and <a href> links then use
            (a data: URI would be repeated for every reference, and browsers
            refuse to open data: PDFs as a top-level page)

Usage: inline-assets.py _site
"""
import base64
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}
ATTR_RE = re.compile(r'\b(src|href|data)="([^"]+)"', re.IGNORECASE)
THUMB_IMG_RE = re.compile(r'<img\b[^>]*\bthumbnail-image\b[^>]*>', re.IGNORECASE)
THUMB_PX = 600  # longest side; listing thumbnails display far smaller

PDF_SCRIPT = """<script>
(function () {
  var pdfs = %s;
  var urls = {};
  Object.keys(pdfs).forEach(function (id) {
    var bin = atob(pdfs[id]), bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    urls[id] = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
  });
  document.querySelectorAll("[data-inline-pdf]").forEach(function (el) {
    var url = urls[el.getAttribute("data-inline-pdf")];
    if (el.tagName === "OBJECT") el.data = url;
    else el.href = url;
  });
})();
</script>
"""


def resolve(page: Path, site: Path, url: str):
    """Return the local file a relative URL points to, or None."""
    parts = urlsplit(html.unescape(url))
    if parts.scheme or parts.netloc or not parts.path or parts.path.startswith("/"):
        return None
    target = (page.parent / unquote(parts.path)).resolve()
    if site not in target.parents or not target.is_file():
        return None
    return target


def data_uri(path: Path, ext: str) -> str:
    return f"data:{IMAGE_TYPES[ext]};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


_thumbs = {}  # source path -> data URI


def thumbnail_uri(target: Path, ext: str) -> str:
    """Data URI of a scaled-down copy, same format; the original if it can't be scaled."""
    if target not in _thumbs:
        uri = None
        if ext in (".png", ".jpg", ".jpeg") and shutil.which("sips"):
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / f"thumb{ext}"
                done = subprocess.run(
                    ["sips", "-Z", str(THUMB_PX), str(target), "--out", str(out)],
                    capture_output=True,
                )
                if done.returncode == 0 and out.is_file() and out.stat().st_size < target.stat().st_size:
                    uri = data_uri(out, ext)
        _thumbs[target] = uri or data_uri(target, ext)
    return _thumbs[target]


def inline_page(page: Path, site: Path, used: set) -> None:
    text = page.read_text(encoding="utf-8")
    pdfs = {}  # target path -> id

    def replace_thumb(m):
        def src(sm):
            target = resolve(page, site, sm.group(2))
            ext = target.suffix.lower() if target else ""
            if ext not in IMAGE_TYPES:
                return sm.group(0)
            used.add(target)
            return f'src="{thumbnail_uri(target, ext)}"'

        return re.sub(r'\b(src)="([^"]+)"', src, m.group(0), count=1)

    def replace(m):
        attr, url = m.group(1), m.group(2)
        target = resolve(page, site, url)
        if target is None:
            return m.group(0)
        ext = target.suffix.lower()
        if ext in IMAGE_TYPES:
            used.add(target)
            return f'{attr}="{data_uri(target, ext)}"'
        if ext == ".pdf":
            used.add(target)
            pdf_id = pdfs.setdefault(target, f"pdf{len(pdfs)}")
            name = html.escape(target.name, quote=True)
            if attr.lower() == "data":
                return f'data-inline-pdf="{pdf_id}"'
            return f'href="#" download="{name}" data-inline-pdf="{pdf_id}"'
        return m.group(0)

    new = ATTR_RE.sub(replace, THUMB_IMG_RE.sub(replace_thumb, text))
    if pdfs:
        payload = "{%s}" % ",".join(
            f'"{pdf_id}":"{base64.b64encode(path.read_bytes()).decode("ascii")}"'
            for path, pdf_id in pdfs.items()
        )
        script = PDF_SCRIPT % payload
        if "</body>" not in new:
            sys.exit(f"inline-assets.py: {page} has no </body>; cannot embed its PDFs")
        new = new.replace("</body>", script + "</body>", 1)
    if new != text:
        page.write_text(new, encoding="utf-8")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    site = Path(sys.argv[1]).resolve()
    used = set()
    for page in sorted(site.rglob("*.html")):
        if "site_libs" in page.relative_to(site).parts:
            continue
        inline_page(page, site, used)
    for path in sorted(used):
        path.unlink()
        print(f"embedded and removed {path.relative_to(site)}")
    # Remove media/ folders left empty.
    for d in sorted(site.rglob("*"), reverse=True):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


if __name__ == "__main__":
    main()
