"""Build the public Greek Brenton Septuagint book pages from the pinned USFM release."""

import argparse
import hashlib
import html
import io
import json
import re
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


SOURCE = (
    "https://raw.githubusercontent.com/gracious-tech/fetch_collection/"
    "1364d7e3de6a48e26bb3d7442721daddad40cb86/bibles/grc_bre/source.zip"
)
SHA256 = "7c3d95d05b542bbf67348e6c28430b7cedfc83858b9125d3d05c574a423c28c6"
SCRIPT_DIR = Path(__file__).resolve().parent
BOOK_FILE = re.compile(r"\d+-([A-Z0-9]{3})grcbrent\.usfm")
VERSE_LABEL = re.compile(r"\d+[a-z]*")


def render_book(book, usfm):
    chapters = {}
    body = []
    paragraph = []
    chapter = None
    verse = None

    def flush_paragraph():
        if paragraph:
            body.append('<p lang="grc">' + "\n".join(paragraph) + "</p>")
            paragraph.clear()

    def finish_chapter():
        flush_paragraph()
        if chapter is not None and not chapters[chapter]:
            body.append("이 전자판에는 이 장의 표지만 있습니다. · "
                        "This edition includes a chapter marker here without numbered verses.")

    for raw_line in usfm.splitlines():
        if not raw_line.strip():
            continue
        marker, _, value = raw_line.strip().partition(" ")
        value = value.strip()
        if marker == r"\id":
            if value.split()[0] != book["id"]:
                raise ValueError(f"Book ID mismatch: {value}")
        elif marker in (r"\h", r"\toc1", r"\toc2", r"\toc3"):
            continue
        elif marker == r"\c":
            finish_chapter()
            chapter = value
            verse = None
            if not chapter.isdigit() or chapter in chapters:
                raise ValueError(f"Invalid chapter in {book['id']}: {chapter}")
            chapters[chapter] = set()
            title = f"{chapter}편 · Psalm {chapter}" if book["id"] == "PSA" else f"{chapter}장 · Chapter {chapter}"
            body.append(f"## {title} {{#chapter-{chapter}}}")
        elif marker == r"\v":
            verse, _, text = value.partition(" ")
            if chapter is None or not VERSE_LABEL.fullmatch(verse) or verse in chapters[chapter] or not text:
                raise ValueError(f"Invalid verse in {book['id']} {chapter}: {value}")
            chapters[chapter].add(verse)
            paragraph.append(f'<strong id="verse-{chapter}-{verse}">{verse}</strong> {html.escape(text)}')
        elif marker in (r"\p", r"\m", r"\nb"):
            flush_paragraph()
            if value:
                if verse is None:
                    raise ValueError(f"Unassigned continuation in {book['id']} {chapter}: {value}")
                paragraph.append(html.escape(value))
        elif marker in (r"\mt1", r"\is1", r"\s1", r"\ip", r"\d"):
            flush_paragraph()
            if value:
                if marker in (r"\is1", r"\s1"):
                    tag = "h3"
                else:
                    tag = "p"
                body.append(f'<{tag} lang="grc">{html.escape(value)}</{tag}>')
        else:
            raise ValueError(f"Unsupported USFM marker {marker} in {book['id']}")
    finish_chapter()

    links = " · ".join(f'<a href="#chapter-{n}">{n}</a>' for n in chapters)
    heading = f"# {book['ko']} · {book['en']}"
    nav = f'<details><summary>장 선택 · Chapters</summary>\n<p>{links}</p>\n</details>'
    markdown = "\n\n".join([heading, nav, *body]) + "\n"
    counts = {"chapters": list(chapters), "verse_count": sum(map(len, chapters.values()))}
    return markdown, counts


def load_archive(path):
    if path:
        data = path.read_bytes()
    else:
        with urlopen(SOURCE, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Archive checksum differs from the pinned eBible Greek Brenton edition")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the pinned source ZIP")
    parser.add_argument("--output", type=Path, default=SCRIPT_DIR.parent / "docs/source-texts/lxx-brenton")
    parser.add_argument("--manifest", type=Path, help="Optional verification and index data in JSON")
    args = parser.parse_args()
    books = json.loads((SCRIPT_DIR / "lxx_brenton_books.json").read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = []
    with ZipFile(io.BytesIO(load_archive(args.archive))) as source:
        members = {}
        for name in source.namelist():
            match = BOOK_FILE.fullmatch(name)
            if match:
                members[match[1]] = name
        if list(members) != [book["id"] for book in books]:
            raise ValueError("Listed books differ from the pinned archive")
        for book in books:
            markdown, counts = render_book(book, source.read(members[book["id"]]).decode("utf-8"))
            data = markdown.encode("utf-8")
            filename = book["slug"] + ".md"
            (args.output / filename).write_bytes(data)
            git_sha = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
            manifest.append({**book, **counts, "filename": filename, "git_blob_sha": git_sha})
    if args.manifest:
        args.manifest.write_bytes((json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"{len(books)} books, {sum(len(b['chapters']) for b in manifest)} chapters, "
          f"{sum(b['verse_count'] for b in manifest)} verse markers")


if __name__ == "__main__":
    main()
