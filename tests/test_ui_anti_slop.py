from __future__ import annotations

import re
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1] / "web"


def _iter_web_source_files() -> list[Path]:
    files = [WEB_ROOT / "index.html"]
    src_dir = WEB_ROOT / "src"
    for path in sorted(src_dir.rglob("*")):
        if path.is_file():
            files.append(path)
    return files


def test_zero_banned_slop_patterns_and_pictograms() -> None:
    files = _iter_web_source_files()
    assert len(files) >= 10

    banned_substrings = [
        "linear-gradient",
        "radial-gradient",
        "conic-gradient",
        "backdrop-filter",
        "backdrop-blur",
        "box-shadow",
        "drop-shadow",
        "rounded-xl",
        "rounded-2xl",
        "999px",
        "9999px",
        "@keyframes",
        "6366f1",
        "scale(",
        "Space Grotesk",
        "Poppins",
        "Roboto",
    ]

    for path in files:
        content = path.read_text(encoding="utf-8")
        lowered = content.lower()

        for ch in content:
            assert ord(ch) <= 0x2600, f"Disallowed pictogram U+{ord(ch):04X} in {path}"

        for token in banned_substrings:
            assert token.lower() not in lowered, f"Banned pattern '{token}' found in {path}"

        assert not re.search(r"\bInter\b", content), f"Banned font 'Inter' found in {path}"

        if path.suffix in {".ts", ".tsx"}:
            assert not re.search(r":\s*any\b|\bas\s+any\b", content), (
                f"Strict TypeScript violation ('any') in {path}"
            )


def test_required_typography_and_exact_css_tokens() -> None:
    index_html = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    styles_css = (WEB_ROOT / "src" / "styles.css").read_text(encoding="utf-8")

    assert "IBM Plex Sans" in index_html or "IBM+Plex+Sans" in index_html
    assert "IBM Plex Mono" in index_html or "IBM+Plex+Mono" in index_html
    assert "IBM Plex Sans" in styles_css
    assert "IBM Plex Mono" in styles_css
    assert "tabular-nums" in styles_css

    required_tokens = {
        "--bg-canvas": "#0B0D10",
        "--bg-panel": "#111419",
        "--bg-elevated": "#181C23",
        "--border-subtle": "#232832",
        "--border-strong": "#353C4A",
        "--text-primary": "#E6E9EF",
        "--text-secondary": "#8F99A8",
        "--text-muted": "#5C6574",
        "--accent-primary": "#3B82F6",
        "--accent-hover": "#60A5FA",
        "--status-nominal": "#22C55E",
        "--status-caution": "#EAB308",
        "--status-alert": "#EF4444",
        "--status-eclipse": "#64748B",
        "--series-thermal": "#F97316",
        "--series-buffer": "#06B6D4",
    }
    for var_name, hex_val in required_tokens.items():
        pattern = rf"{re.escape(var_name)}\s*:\s*{re.escape(hex_val)}\s*;"
        assert re.search(pattern, styles_css), f"Missing or altered token {var_name}: {hex_val}"


def test_web_dist_built() -> None:
    dist_index = WEB_ROOT / "dist" / "index.html"
    assert dist_index.exists(), "web/dist/index.html missing; run `npm run build` inside web/"
