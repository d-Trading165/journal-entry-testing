"""Draw the first-two-digits chart as an SVG, from the schedule the test wrote."""
from __future__ import annotations

from pathlib import Path
from typing import List

from .ledger import read_csv, write_text

W, H = 1280, 640
PANEL, GRID, BAR, FLAG, LINE = "#FBF8F0", "#E3D8C0", "#B79B6A", "#6E1A33", "#33242A"
TEXT, DIM = "#33242A", "#5C4A40"
SANS = "Segoe UI, Inter, Helvetica, Arial, sans-serif"
SERIF = "Georgia, 'Iowan Old Style', serif"


def _text(x: float, y: float, content: str, size: int = 24, fill: str = DIM, anchor: str = "start",
          family: str = SANS) -> str:
    content = content.replace("&", "&amp;").replace("<", "&lt;")
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}">{content}</text>')


def first_two_digits_svg(schedule: Path) -> str:
    rows = read_csv(schedule)
    observed = [int(r["observed_excl_recurring"]) for r in rows]
    expected = [float(r["expected_excl_recurring"]) for r in rows]
    flagged = [r["flagged_excl_recurring"] == "Y" for r in rows]
    digits = [int(r["first_two_digits"]) for r in rows]
    n = sum(observed)

    left, right, top, bottom = 96, 1232, 190, 548
    top_value = max(max(observed), max(expected))
    step = 25 if top_value <= 150 else 50
    axis_max = (int(top_value / step) + 1) * step
    slot = (right - left) / len(rows)

    def x(i: int) -> float:
        return left + slot * (i + 0.5)

    def y(value: float) -> float:
        return bottom - (bottom - top) * value / axis_max

    out: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">',
        "<title>Purchase invoices: first two digits against Benford's law</title>",
        f"<desc>Bar chart of how many of {n:,} purchase invoices start with each pair of digits from 10 to 99, "
        "with the count Benford's law predicts drawn as a line. "
        + "; ".join(f"invoices starting {d}: {o} against {e:.0f} expected"
                    for d, o, e, f in zip(digits, observed, expected, flagged) if f)
        + ".</desc>",
        f'<rect width="{W}" height="{H}" fill="{PANEL}"/>',
        _text(56, 70, "Purchase invoices: first two digits against Benford's law", 38, TEXT, family=SERIF),
        _text(56, 112, f"{n:,} invoices by gross value, fixed recurring charges removed", 25),
    ]
    # legend
    lx, ly = 56, 156
    out.append(f'<rect x="{lx}" y="{ly - 18}" width="22" height="22" rx="3" fill="{BAR}"/>')
    out.append(_text(lx + 32, ly, "Invoices counted"))
    out.append(f'<rect x="{lx + 250}" y="{ly - 18}" width="22" height="22" rx="3" fill="{FLAG}"/>')
    out.append(_text(lx + 282, ly, "More than chance allows"))
    out.append(f'<line x1="{lx + 590}" y1="{ly - 7}" x2="{lx + 626}" y2="{ly - 7}" stroke="{LINE}" stroke-width="3"/>')
    out.append(_text(lx + 638, ly, "Expected under Benford's law"))
    # grid and axes
    for value in range(0, axis_max + 1, step):
        out.append(f'<line x1="{left}" y1="{y(value):.1f}" x2="{right}" y2="{y(value):.1f}" stroke="{GRID}" '
                   f'stroke-width="{2 if value == 0 else 1}"/>')
        out.append(_text(left - 14, y(value) + 8, str(value), 22, anchor="end"))
    for i, d in enumerate(digits):
        if d % 10 == 0 or d == 99:
            out.append(_text(x(i), bottom + 34, str(d), 22, anchor="middle"))
    out.append(_text((left + right) / 2, H - 22, "First two digits of the invoice value", 24, anchor="middle"))
    # bars
    width = slot - 3.5
    for i, (count, flag) in enumerate(zip(observed, flagged)):
        if count:
            out.append(f'<rect x="{x(i) - width / 2:.1f}" y="{y(count):.1f}" width="{width:.1f}" '
                       f'height="{bottom - y(count):.1f}" rx="2" fill="{FLAG if flag else BAR}"/>')
    # expected line
    points = " ".join(f"{x(i):.1f},{y(value):.1f}" for i, value in enumerate(expected))
    out.append(f'<polyline points="{points}" fill="none" stroke="{LINE}" stroke-width="3" '
               'stroke-linejoin="round"/>')
    # direct label on each flagged digit group
    for i, (d, count, value, flag) in enumerate(zip(digits, observed, expected, flagged)):
        if flag:
            anchor = "end" if x(i) > (left + right) / 2 + 200 else "start"
            tx = x(i) + (-16 if anchor == "end" else 16)
            out.append(_text(tx, y(count) + 4, f"{d}: {count} invoices, {value:.0f} expected", 24, TEXT, anchor))
    out.append("</svg>\n")
    return "".join(out)


def write(output: Path) -> Path:
    path = Path(output) / "benford_first_two_digits.svg"
    write_text(path, first_two_digits_svg(Path(output) / "JE-01.5a_benford_first_two_digits.csv"))
    return path
