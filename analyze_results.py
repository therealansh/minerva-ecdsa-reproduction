"""Render a success-rate figure from the frozen noiseless trials, using only Python."""
import csv
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

RESULTS = Path(__file__).resolve().parent / "results"


def read_counts(path):
    groups = defaultdict(list)
    seen = set()
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            group = int(row["samples"]), row["recenter"]
            identity = (*group, row["seed"])
            if identity in seen:
                raise ValueError(f"Duplicate trial: {identity}")
            seen.add(identity)
            flags = [row[name] for name in ("verified", "success", "timed_out", "recenter")]
            if any(flag not in ("True", "False") for flag in flags):
                raise ValueError(f"Invalid flag: {identity}")
            verified, success, timeout, _ = [flag == "True" for flag in flags]
            if success != verified or (verified and (timeout or row["key"] != row["expected_key"])):
                raise ValueError(f"Inconsistent outcome: {identity}")
            groups[group].append((verified, timeout))
    return groups


def render(groups, output):
    height = 125 + 52 * len(groups)
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      width="800", height=str(height), viewBox=f"0 0 800 {height}")
    ET.SubElement(root, "title").text = "Verified recovery rates on noiseless simulated trials"
    ET.SubElement(root, "rect", width="800", height=str(height), fill="white")

    def label(x, y, content, size=15):
        node = ET.SubElement(root, "text", x=str(x), y=str(y), fill="#172635",
                             attrib={"font-family": "Arial, sans-serif", "font-size": str(size)})
        node.text = content

    label(24, 35, "Verified recoveries within the 20-second cutoff", 25)
    label(24, 62, "Noiseless simulation · five shared seeds · 90 selected signatures")
    label(24, 99, "Signatures")
    label(134, 99, "Recenter")
    label(236, 99, "Verified recovery rate (0–100%)")
    label(637, 99, "Timeouts")
    for i, ((samples, recenter), outcomes) in enumerate(sorted(groups.items())):
        y = 130 + i * 52
        total = len(outcomes)
        verified = sum(success for success, _ in outcomes)
        timeouts = sum(timeout for _, timeout in outcomes)
        rate = verified / total
        label(24, y, f"{samples:,}")
        label(134, y, "On" if recenter == "True" else "Off")
        ET.SubElement(root, "rect", x="236", y=str(y-13), width="258", height="16", fill="#e5ebed")
        ET.SubElement(root, "rect", x="236", y=str(y-13), width=str(258*rate), height="16", fill="#126859")
        label(510, y, f"{verified}/{total} ({rate:.0%})")
        label(637, y, f"{timeouts}/{total}")
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


SOLVED_FILL = ["#f0efec", "#9ec5f4", "#6da7ec", "#3987e5", "#1c5cab", "#0d366b"]  # 0..5 solved


def render_grid(path, output):
    """Heatmap: rows = lattice dimension D, columns = largest BKZ block size allowed."""
    with path.open(newline="") as handle:
        cells = [c for c in csv.DictReader(handle) if c["samples"] == "1000"
                 and c["recenter"] == "True" and float(c["noise_sigma"]) == 0]
    dims = sorted({int(c["dimension"]) for c in cells})
    stages = list(dict.fromkeys(c["block_size_cap"] for c in cells))
    cw, ch, left, top = 64, 42, 120, 130
    width, height = left + cw * len(stages) + 24, top + ch * len(dims) + 70
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      width=str(width), height=str(height), viewBox=f"0 0 {width} {height}")
    ET.SubElement(root, "title").text = "Verified recoveries by lattice dimension and BKZ block size"
    ET.SubElement(root, "rect", width=str(width), height=str(height), fill="white")
    defs = ET.SubElement(root, "defs")
    hatch = ET.SubElement(defs, "pattern", id="hatch", width="6", height="6",
                          patternUnits="userSpaceOnUse", patternTransform="rotate(45)")
    ET.SubElement(hatch, "line", x1="0", y1="0", x2="0", y2="6", stroke="#8a8f94", attrib={"stroke-width": "1.5"})

    def label(x, y, content, size=14, anchor="start", fill="#172635", weight="normal"):
        node = ET.SubElement(root, "text", x=str(x), y=str(y), fill=fill,
                             attrib={"font-family": "Arial, sans-serif", "font-size": str(size),
                                     "text-anchor": anchor, "font-weight": weight})
        node.text = content

    label(24, 35, "Verified recoveries by lattice dimension and BKZ block size", 22)
    label(24, 60, "1,000 noiseless signatures · recentering on · five seeds · 20-second cutoff per run")
    label(left + cw * len(stages) / 2, 98, "Largest BKZ block size allowed (progressive: LLL, then 15 → cap)", 13, "middle")
    label(24, top - 10, "Dimension D", 13)
    for j, stage in enumerate(stages):
        label(left + cw * j + cw / 2, top - 10, stage, 13, "middle")
    by_key = {(int(c["dimension"]), c["block_size_cap"]): c for c in cells}
    for i, dim in enumerate(dims):
        y = top + ch * i
        label(24, y + ch / 2 + 5, str(dim))
        for j, stage in enumerate(stages):
            c = by_key[dim, stage]
            solved, unresolved, trials = int(c["solved"]), int(c["unresolved"]), int(c["trials"])
            x = left + cw * j
            fill = SOLVED_FILL[round(5 * solved / trials)]
            rect = ET.SubElement(root, "rect", x=str(x + 1), y=str(y + 1), width=str(cw - 2),
                                 height=str(ch - 2), rx="3", fill=fill)
            ET.SubElement(rect, "title").text = (
                f"D={dim}, cap {stage}: {solved} solved, {c['failed']} failed, {unresolved} timed out of {trials}")
            if unresolved:
                ET.SubElement(root, "rect", x=str(x + 1), y=str(y + 1), width=str(cw - 2),
                              height=str(ch - 2), rx="3", fill="url(#hatch)", opacity="0.55")
            ink = "white" if solved / trials >= 0.6 else "#172635"
            label(x + cw / 2, y + ch / 2 + (0 if unresolved else 5), f"{solved}/{trials}", 14, "middle", ink, "bold")
            if unresolved:
                label(x + cw / 2, y + ch / 2 + 15, f"{unresolved} t/o", 11, "middle", ink)
    ly = top + ch * len(dims) + 30
    label(24, ly, "Cell = keys recovered and verified (candidate·G = Q) out of five seeds.", 13)
    ET.SubElement(root, "rect", x="24", y=str(ly + 12), width="22", height="14", fill="url(#hatch)", stroke="#8a8f94")
    label(54, ly + 24, "Hatched / “t/o”: runs that hit the 20-second cutoff before finishing this block size (outcome unknown, not a failure).", 12)
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


# ---------------------------------------------------------------- paper-style figures

INK, INK2, RULE = "#0b0b0b", "#52514e", "#e2e1dc"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]  # dataviz categorical slots 1-4, fixed order
# Minerva Table 2 noise, sdev / iter_time, i.e. in ladder iterations (= nonce bits).
PAPER_SIGMA = {"tpm": 211.3 / 236.1, "card": 451.3 / 371.5, "sw": 17.2 / 12.7}
# Minerva §§6.2, 6.4: first N with any success (geometric bounds, SVP).
PAPER_MIN_N = {("sim", False): 1000, ("sim", True): 500, ("tpm", True): 900,
               ("card", True): 2100, ("sw", True): 1200}
# Minerva Fig. 9 (success averaged over D = 50..140), read by eye from the figure: about ±0.05, ±50 N.
PAPER_FIG9 = {
    ("sim", True): [(500, .14), (600, .38), (700, .57), (800, .65), (900, .73), (1000, .86), (1200, .90),
                    (1400, .95), (1600, .97), (1800, .99), (2000, 1), (3000, 1), (6000, 1)],
    ("sim", False): [(500, 0), (1000, .01), (1100, .04), (1200, .10), (1300, .30), (1400, .44), (1500, .66),
                     (1700, .75), (1900, .83), (2000, .86), (2200, .90), (2500, .96), (3000, .97), (3300, .99)],
    ("tpm", True): [(500, 0), (1000, .01), (1200, .06), (1400, .15), (1500, .27), (1800, .42), (2000, .55),
                    (2200, .60), (2500, .79), (3000, .89), (3500, .94), (4000, .97), (6000, .97)],
    ("sw", True): [(500, 0), (1500, .02), (2000, .10), (2300, .27), (2500, .40), (2700, .58), (3000, .71),
                   (3500, .82), (4000, .90), (5000, .96), (6000, .97)],
    ("card", True): [(500, 0), (3000, .01), (4000, .03), (4500, .08), (5000, .14), (5500, .23), (6000, .29)],
}


def _svg(width, height, title):
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      width=str(width), height=str(height), viewBox=f"0 0 {width} {height}")
    ET.SubElement(root, "title").text = title
    ET.SubElement(root, "rect", width=str(width), height=str(height), fill="white")
    return root


def _text(root, x, y, content, size=13, anchor="start", fill=INK, weight="normal"):
    node = ET.SubElement(root, "text", x=f"{x:.1f}", y=f"{y:.1f}", fill=fill,
                         attrib={"font-family": "Arial, sans-serif", "font-size": str(size),
                                 "text-anchor": anchor, "font-weight": weight})
    node.text = content
    return node


def _line(root, x1, y1, x2, y2, stroke=RULE, width=1, dash=None):
    attrib = {"stroke-width": str(width)}
    if dash:
        attrib["stroke-dasharray"] = dash
    ET.SubElement(root, "line", x1=f"{x1:.1f}", y1=f"{y1:.1f}", x2=f"{x2:.1f}", y2=f"{y2:.1f}",
                  stroke=stroke, attrib=attrib)


def _read(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _cell_counts(trials):
    """(noise, N, D, recenter) -> (verified, trials)."""
    cells = defaultdict(lambda: [0, 0])
    for row in trials:
        key = float(row["noise_sigma"]), int(row["samples"]), int(row["dimension"]), row["recenter"] == "True"
        cells[key][0] += row["verified"] == "True"
        cells[key][1] += 1
    return cells


def _rate_by_n(cells, sigma, recenter):
    """Success probability averaged over every dimension, as in Minerva Figs. 6-13."""
    totals = defaultdict(lambda: [0, 0])
    for (s, n, _, rec), (ok, total) in cells.items():
        if s == sigma and rec == recenter:
            totals[n][0] += ok
            totals[n][1] += total
    return [(n, ok / total) for n, (ok, total) in sorted(totals.items())]


def _line_chart(root, x0, y0, w, h, xmax, xticks, title, series, legend=(0.62, 0.55)):
    """series: (label, color, points, dashed, ours). Ours = solid with markers; paper = dashed."""
    _text(root, x0, y0 - 14, title, 15, weight="bold")
    sx = lambda v: x0 + w * v / xmax
    sy = lambda v: y0 + h - h * v
    for tick in (0, .2, .4, .6, .8, 1):
        _line(root, x0, sy(tick), x0 + w, sy(tick), RULE)
        _text(root, x0 - 8, sy(tick) + 4, f"{tick:.1f}", 11, "end", INK2)
    for tick in xticks:
        _text(root, sx(tick), y0 + h + 18, f"{tick:,}", 11, "middle", INK2)
    _line(root, x0, y0 + h, x0 + w, y0 + h, INK2)
    _text(root, x0 + w / 2, y0 + h + 38, "Number of signatures (N)", 12, "middle", INK2)
    label = _text(root, x0 - 40, y0 + h / 2, "Success probability", 12, "middle", INK2)
    label.set("transform", f"rotate(-90 {x0 - 40} {y0 + h / 2})")
    for name, color, points, dashed, ours in series:
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(n):.1f},{sy(p):.1f}"
                        for i, (n, p) in enumerate(points) if n <= xmax)
        attrib = {"stroke-width": "2", "stroke-linejoin": "round", "fill": "none"}
        if dashed:
            attrib["stroke-dasharray"] = "6 4"
        ET.SubElement(root, "path", d=path, stroke=color, attrib=attrib)
        if ours:
            for n, p in points:
                dot = ET.SubElement(root, "circle", cx=f"{sx(n):.1f}", cy=f"{sy(p):.1f}", r="4",
                                    fill=color, stroke="white", attrib={"stroke-width": "2"})
                ET.SubElement(dot, "title").text = f"{name}: N={n:,}, success {p:.0%}"
    lx = x0 + w * legend[0]  # legend anchored at (x fraction, y value) where the curves leave room
    for i, (name, color, _, dashed, ours) in enumerate(series):
        ly = sy(legend[1]) + 14 + 18 * i
        _line(root, lx, ly - 4, lx + 28, ly - 4, color, 2, "6 4" if dashed else None)
        if ours:
            ET.SubElement(root, "circle", cx=f"{lx + 14}", cy=f"{ly - 4}", r="4", fill=color,
                          stroke="white", attrib={"stroke-width": "2"})
        _text(root, lx + 36, ly, name, 12, fill=INK)


def render_success_vs_n(trials, noisy, output):
    """Counterpart of Minerva Fig. 9, split into noiseless and noisy panels (one y-axis each)."""
    cells, noisy_cells = _cell_counts(trials), _cell_counts(noisy)
    width, height = 1000, 850
    root = _svg(width, height, "Success probability vs signatures, ours and Minerva Fig. 9")
    _text(root, 24, 34, "Success probability vs number of signatures: this project vs Minerva Fig. 9", 21)
    _text(root, 24, 58, "Averaged over all tested dimensions · geometric bounds · SVP with progressive BKZ 15–55", 12,
          fill=INK2)
    _text(root, 24, 76, "Solid + dots = this project (5 seeds, 20-second cutoff) · dashed = Minerva Fig. 9, "
          "read by eye (about ±0.05)", 12, fill=INK2)
    _line_chart(root, 90, 130, 860, 250, 3000, range(500, 3001, 500),
                "Noiseless (sim): recentering on vs off", [
                    ("Ours, recentering", SERIES[0], _rate_by_n(cells, 0, True), False, True),
                    ("Ours, no recentering", SERIES[1], _rate_by_n(cells, 0, False), False, True),
                    ("Minerva, recentering", SERIES[0], PAPER_FIG9["sim", True], True, False),
                    ("Minerva, no recentering", SERIES[1], PAPER_FIG9["sim", False], True, False),
                ], legend=(0.72, 0.45))
    series = []
    for i, name in enumerate(("tpm", "card", "sw")):
        sigma = round(PAPER_SIGMA[name], 3)
        series.append((f"Ours, Gaussian σ = {sigma} ({name} level)", SERIES[i + 1],
                       _rate_by_n(noisy_cells, sigma, True), False, True))
    for i, name in enumerate(("tpm", "card", "sw")):
        series.append((f"Minerva {name}, real data", SERIES[i + 1], PAPER_FIG9[name, True], True, False))
    _line_chart(root, 90, 505, 860, 250, 6000, range(1000, 6001, 1000),
                "Noisy, recentering on: Gaussian noise at the σ Minerva Table 2 estimates vs the real datasets", series,
                legend=(0.02, 1.0))
    _text(root, 24, 830, "Noiseless panel averages D = 50–140 step 10; noisy panel D = 60–140 step 20; Minerva averages "
          "D = 50–140 step 2 over randomly sampled signatures.", 11, fill=INK2)
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


VIRIDIS = ["#440154", "#482475", "#414487", "#355f8d", "#2a788e", "#21918c",
           "#22a884", "#44bf70", "#7ad151", "#bddf26", "#fde725"]  # matplotlib viridis at 0, 0.1, ..., 1
PAPER_FONT = "DejaVu Sans, Arial, sans-serif"  # matplotlib's default, as in the paper's figures


def _ptext(root, x, y, content, size=11, anchor="middle", rotate=False):
    node = _text(root, x, y, content, size, anchor)
    node.set("font-family", PAPER_FONT)
    if rotate:
        node.set("transform", f"rotate(-90 {x:.1f} {y:.1f})")


def _edges(values):
    """Cell boundaries halfway between grid points, like matplotlib's pcolormesh on an uneven grid."""
    mids = [(a + b) / 2 for a, b in zip(values, values[1:])]
    return [values[0] - (mids[0] - values[0])] + mids + [values[-1] + (values[-1] - mids[-1])]


def _heatmap(root, x0, y0, w, h, title, cells, sigma, ns, dims, xticks, xlabel, ylabel):
    """One panel in the style of Minerva Fig. 5: linear N and D axes, viridis cells, red dashes at min(N)."""
    xe, ye = _edges(ns), _edges(dims)
    sx = lambda v: x0 + w * (v - xe[0]) / (xe[-1] - xe[0])
    sy = lambda v: y0 + h - h * (v - ye[0]) / (ye[-1] - ye[0])
    for j, n in enumerate(ns):
        for i, dim in enumerate(dims):
            ok, total = cells.get((sigma, n, dim, True), (0, 0))
            if not total:
                continue
            rect = ET.SubElement(root, "rect", x=f"{sx(xe[j]):.2f}", y=f"{sy(ye[i + 1]):.2f}",
                                 width=f"{sx(xe[j + 1]) - sx(xe[j]) + 0.4:.2f}",  # +0.4 hides seams
                                 height=f"{sy(ye[i]) - sy(ye[i + 1]) + 0.4:.2f}",
                                 fill=VIRIDIS[round(10 * ok / total)], attrib={"shape-rendering": "crispEdges"})
            ET.SubElement(rect, "title").text = f"N={n:,}, D={dim}: {ok}/{total} verified"
    first = min((n for (s, n, _, rec), (ok, _) in cells.items() if s == sigma and rec and ok), default=None)
    if first:
        _line(root, sx(first), y0, sx(first), y0 + h, "#d62728", 1.2, "4 3")
    ET.SubElement(root, "rect", x=str(x0), y=str(y0), width=str(w), height=str(h), fill="none",
                  stroke="black", attrib={"stroke-width": "0.8"})
    for tick in xticks:
        if xe[0] <= tick <= xe[-1]:
            _line(root, sx(tick), y0 + h, sx(tick), y0 + h + 4, "black", 0.8)
            _ptext(root, sx(tick), y0 + h + 16, str(tick), 10)
    for tick in range(60, 141, 20):
        if ye[0] <= tick <= ye[-1]:
            _line(root, x0 - 4, sy(tick), x0, sy(tick), "black", 0.8)
            _ptext(root, x0 - 7, sy(tick) + 3.5, str(tick), 10, "end")
    _ptext(root, x0 + w / 2, y0 - 6, title, 12)
    if xlabel:
        _ptext(root, x0 + w / 2, y0 + h + 32, "Number of signatures (N)", 10)
    if ylabel:
        _ptext(root, x0 - 34, y0 + h / 2, "Dimension of matrix (D)", 10, rotate=True)


def render_heatmaps(trials, noisy, output):
    """Counterpart of Minerva Fig. 5: card / sim / sw / tpm panels, success out of 5 tries, shared colour bar.

    sim is our noiseless sweep; card, sw and tpm are our Gaussian timing noise at the sigma Minerva Table 2
    estimates for those datasets. Every panel uses geometric bounds with recentering.
    """
    cells, noisy_cells = _cell_counts(trials), _cell_counts(noisy)
    sims = {k: v for k, v in cells.items() if k[3]}
    ns, dims = sorted({k[1] for k in sims}), sorted({k[2] for k in sims})
    nns, ndims = sorted({k[1] for k in noisy_cells}), sorted({k[2] for k in noisy_cells})
    panels = [("card", noisy_cells, round(PAPER_SIGMA["card"], 3), nns, ndims),
              ("sim", sims, 0.0, ns, dims),
              ("sw", noisy_cells, round(PAPER_SIGMA["sw"], 3), nns, ndims),
              ("tpm", noisy_cells, round(PAPER_SIGMA["tpm"], 3), nns, ndims)]
    w, h, left, top, gap_x, gap_y = 330, 210, 62, 26, 46, 66
    width, height = left + 2 * w + gap_x + 80, top + 2 * h + gap_y + 44
    root = _svg(width, height, "Success heatmaps over signatures and dimension, Minerva Fig. 5 style")
    for k, (name, data, sigma, xs, ds) in enumerate(panels):
        col, row = k % 2, k // 2
        title = "sim (noiseless)" if name == "sim" else f"Gaussian σ = {sigma} ({name} level)"
        _heatmap(root, left + col * (w + gap_x), top + row * (h + gap_y), w, h, title, data, sigma, xs, ds,
                 range(1000, 7001, 1000) if xs[-1] > 3000 else range(500, 3001, 500), row == 1, col == 0)
    bar_x, bar_w = left + 2 * w + gap_x + 18, 14
    grad = ET.SubElement(ET.SubElement(root, "defs"), "linearGradient", id="viridis", x1="0", y1="1", x2="0", y2="0")
    for i, colour in enumerate(VIRIDIS):
        ET.SubElement(grad, "stop", offset=f"{i / 10:g}", attrib={"stop-color": colour})
    bar_h = 2 * h + gap_y
    ET.SubElement(root, "rect", x=str(bar_x), y=str(top), width=str(bar_w), height=str(bar_h),
                  fill="url(#viridis)", stroke="black", attrib={"stroke-width": "0.8"})
    for value in range(6):
        y = top + bar_h - bar_h * value / 5
        _line(root, bar_x + bar_w, y, bar_x + bar_w + 4, y, "black", 0.8)
        _ptext(root, bar_x + bar_w + 7, y + 3.5, str(value), 10, "start")
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


def render_noise(summary, output):
    """Noise-tolerance table as two small multiples (one y-axis each), with Minerva's dataset noise marked."""
    rows = [(float(r["noise_sigma"]), int(r["successes"]), int(r["trials"]), float(r["median_bound_violations"]))
            for r in summary]
    width, height = 1000, 470
    root = _svg(width, height, "Noise tolerance at 1,000 signatures and D = 90")
    _text(root, 24, 34, "Noise tolerance: 1,000 signatures, D = 90, recentering, five seeds", 21)
    _text(root, 24, 58, "σ is Gaussian timing noise in ladder iterations (one iteration = one nonce bit). "
          "Orange dashes: noise Minerva Table 2 estimates for its real datasets.", 12, fill=INK2)
    xmax, w, h = 1.4, 380, 250
    panels = (("Keys recovered (of 5)", lambda r: r[1] / r[2], 5, [0, 1, 2, 3, 4, 5]),
              ("Wrong bounds among the 90 nonces (median)", lambda r: r[3], 40, [0, 10, 20, 30, 40]))
    for p, (title, value, ymax, yticks) in enumerate(panels):
        x0, y0 = 80 + p * (w + 110), 120
        sx = lambda v: x0 + w * v / xmax
        sy = lambda v: y0 + h - h * v / ymax
        _text(root, x0, y0 - 14, title, 15, weight="bold")
        for tick in yticks:
            _line(root, x0, sy(tick), x0 + w, sy(tick))
            _text(root, x0 - 8, sy(tick) + 4, str(tick), 11, "end", INK2)
        for tick in (0, .2, .4, .6, .8, 1.0, 1.2, 1.4):
            _text(root, sx(tick), y0 + h + 18, f"{tick:g}", 11, "middle", INK2)
        _line(root, x0, y0 + h, x0 + w, y0 + h, INK2)
        _text(root, x0 + w / 2, y0 + h + 38, "Noise σ (nonce bits)", 12, "middle", INK2)
        for k, (name, sigma) in enumerate(sorted(PAPER_SIGMA.items(), key=lambda kv: kv[1])):
            _line(root, sx(sigma), y0, sx(sigma), y0 + h, SERIES[1], 1.5, "6 4")
            _text(root, sx(sigma) + 4, y0 + 12 + 14 * k, name, 11, fill=INK2)
        scaled = [(r[0], value(r) * (5 if p == 0 else 1)) for r in rows]
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(s):.1f},{sy(v):.1f}" for i, (s, v) in enumerate(scaled))
        ET.SubElement(root, "path", d=path, stroke=SERIES[0], fill="none", attrib={"stroke-width": "2"})
        for (s, v), r in zip(scaled, rows):
            dot = ET.SubElement(root, "circle", cx=f"{sx(s):.1f}", cy=f"{sy(v):.1f}", r="4", fill=SERIES[0],
                                stroke="white", attrib={"stroke-width": "2"})
            ET.SubElement(dot, "title").text = f"σ={s:g}: {r[1]}/{r[2]} recovered, median {r[3]:g} wrong bounds"
    _text(root, 24, 450, "Minerva has no σ sweep; its noisy evidence is the three real datasets (see the noisy "
          "panel of the success-vs-N figure).", 11, fill=INK2)
    ET.ElementTree(root).write(output, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    render(read_counts(RESULTS / "trials.csv"), RESULTS / "success_by_sample_count.svg")
    if (RESULTS / "grid_summary.csv").exists():
        render_grid(RESULTS / "grid_summary.csv", RESULTS / "success_by_dimension_and_block_size.svg")
    if (RESULTS / "noise_summary.csv").exists():
        render_noise(_read(RESULTS / "noise_summary.csv"), RESULTS / "noise_tolerance.svg")
    if (RESULTS / "grid_trials.csv").exists() and (RESULTS / "noisy_grid_trials.csv").exists():
        grid, noisy = _read(RESULTS / "grid_trials.csv"), _read(RESULTS / "noisy_grid_trials.csv")
        render_success_vs_n(grid, noisy, RESULTS / "success_vs_signatures_vs_paper.svg")
        render_heatmaps(grid, noisy, RESULTS / "success_heatmaps_vs_paper.svg")
