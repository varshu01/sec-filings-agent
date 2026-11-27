from pathlib import Path

from bs4 import BeautifulSoup

RAW_DIR = Path("data/raw")
TEXT_DIR = Path("data/text")
TEXT_DIR.mkdir(parents=True, exist_ok=True)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    # Remove scripts, styles, and hidden XBRL metadata at the top of the file
    for tag in soup(["script", "style"]):
        tag.decompose()
    for tag in soup.find_all(["ix:header"]):
        tag.decompose()
    text = soup.get_text("\n")
    # Collapse empty lines and extra spaces
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


if __name__ == "__main__":
    for path in RAW_DIR.glob("*.html"):
        text = html_to_text(path.read_text(encoding="utf-8"))
        out = TEXT_DIR / (path.stem + ".txt")
        out.write_text(text, encoding="utf-8")
        print(f"{path.name} -> {out.name}: {len(text):,} characters, {len(text.splitlines()):,} lines")