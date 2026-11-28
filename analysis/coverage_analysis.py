#!/usr/bin/env python3
"""Wheelchair-rating coverage of everyday places in Munich (OpenStreetMap / Wheelmap).

Reads the two Overpass exports in data/osm/ and prints:
  * overall share of places that carry a wheelchair=* tag
  * coverage by place type
  * coverage by postcode (lowest / highest)
  * coverage by distance from Marienplatz
and renders figures/munich_wheelchair_coverage.png.

Usage (from the repo root):
    pip3 install matplotlib
    python3 analysis/coverage_analysis.py
"""
import collections, json, math, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATED = os.path.join(ROOT, "data/osm/rated.geojson")
UNRATED = os.path.join(ROOT, "data/osm/unrated.geojson")
FIG = os.path.join(ROOT, "figures/munich_wheelchair_coverage.png")
MARIENPLATZ = (11.5755, 48.1374)


def load(path):
    out = []
    for f in json.load(open(path))["features"]:
        if f["geometry"]["type"] != "Point":
            continue
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        out.append({"lon": lon, "lat": lat, "postcode": p.get("addr:postcode"),
                    "type": p.get("amenity") or ("shop" if p.get("shop") else "other"),
                    "wheelchair": p.get("wheelchair")})
    return out


def km_from_centre(pl):
    return math.hypot((pl["lon"] - MARIENPLATZ[0]) * 74.4, (pl["lat"] - MARIENPLATZ[1]) * 111.2)


def main():
    R, U = load(RATED), load(UNRATED)
    total = len(R) + len(U)
    print(f"rated {len(R)}  unrated {len(U)}  share rated {100*len(R)/total:.1f}%\n")

    print("Ratings among rated places:", collections.Counter(r["wheelchair"] for r in R).most_common(3), "\n")

    cr = collections.Counter(r["type"] for r in R)
    cu = collections.Counter(u["type"] for u in U)
    print(f"{'type':18}{'places':>8}{'rated':>8}")
    for k in sorted(set(cr) | set(cu), key=lambda k: -(cr[k] + cu[k])):
        n = cr[k] + cu[k]
        if n >= 30:
            print(f"{k:18}{n:8}{100*cr[k]/n:7.0f}%")

    pr = collections.Counter(r["postcode"] for r in R if r["postcode"])
    pu = collections.Counter(u["postcode"] for u in U if u["postcode"])
    rows = sorted(((k, pr[k] + pu[k], 100 * pr[k] / (pr[k] + pu[k]))
                   for k in set(pr) | set(pu) if k.startswith("8") and pr[k] + pu[k] >= 60),
                  key=lambda r: r[2])
    print("\nLowest-coverage postcodes (>=60 places):")
    for pc, n, s in rows[:8]:
        print(f"  {pc}  {n:4} places  {s:3.0f}%")
    print("Highest:")
    for pc, n, s in rows[-4:]:
        print(f"  {pc}  {n:4} places  {s:3.0f}%")

    print("\nBy distance from Marienplatz:")
    for lo, hi in [(0, 3), (3, 6), (6, 9), (9, 30)]:
        r = sum(lo <= km_from_centre(x) < hi for x in R)
        u = sum(lo <= km_from_centre(x) < hi for x in U)
        if r + u:
            print(f"  {lo}-{hi} km  {r+u:5} places  {100*r/(r+u):3.0f}% rated")

    render(R, U, cr, cu, total)


def render(R, U, cr, cu, total):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    lat0 = 48.14
    dx = 0.6 / (111.32 * math.cos(math.radians(lat0)))
    dy = 0.6 / 111.32
    cell = lambda p: (int(p["lon"] // dx), int(p["lat"] // dy))
    r = collections.Counter(cell(p) for p in R)
    u = collections.Counter(cell(p) for p in U)
    cmap = LinearSegmentedColormap.from_list("c", ["#c0392b", "#e6b33a", "#2e8b57"])

    fig, (ax, bx) = plt.subplots(1, 2, figsize=(16, 8), gridspec_kw={"width_ratios": [1.25, 1]})
    for k in set(r) | set(u):
        n = r[k] + u[k]
        if n >= 8:
            ax.add_patch(plt.Rectangle((k[0] * dx, k[1] * dy), dx, dy, color=cmap(r[k] / n), lw=0))
    ax.plot(*MARIENPLATZ, "k*", ms=14)
    ax.annotate("Marienplatz", MARIENPLATZ, xytext=(6, 6), textcoords="offset points", fontsize=10)
    for name, lo, la in [("Pasing/Aubing", 11.43, 48.15), ("Trudering", 11.66, 48.12),
                         ("Bogenhausen", 11.62, 48.155), ("Schwabing", 11.58, 48.165)]:
        ax.annotate(name, (lo, la), fontsize=9, color="#222")
    ax.set_aspect(1 / math.cos(math.radians(lat0)))
    ax.autoscale_view(); ax.set_xticks([]); ax.set_yticks([])
    ax.set_title("Share of places with a wheelchair rating\n(600 m cells, >=8 places; red = mostly unrated)", fontsize=12)
    sm = plt.cm.ScalarMappable(cmap=cmap); sm.set_array([0, 100])
    fig.colorbar(sm, ax=ax, fraction=0.035, label="% rated")

    cats = ["kindergarten", "school", "doctors", "community_centre", "university", "dentist",
            "clinic", "restaurant", "shop", "pharmacy", "bank", "cinema"]
    vals = [100 * cr[c] / (cr[c] + cu[c]) for c in cats]
    bx.barh([f"{c.replace('_', ' ')} (n={cr[c]+cu[c]})" for c in cats], vals, color=[cmap(v / 100) for v in vals])
    bx.invert_yaxis(); bx.set_xlim(0, 100); bx.set_xlabel("% rated")
    for i, v in enumerate(vals):
        bx.text(v + 1, i, f"{v:.0f}%", va="center")
    bx.set_title("Coverage by place type", fontsize=12)
    for s in ("top", "right"):
        bx.spines[s].set_visible(False)
    fig.suptitle(f"Munich: {100*len(R)/total:.0f}% of {total:,} everyday places have a wheelchair rating in OpenStreetMap/Wheelmap",
                 fontsize=14, y=0.98)
    fig.text(0.01, 0.01, "Data: (c) OpenStreetMap contributors (ODbL), queried via Overpass, 28 Nov 2026", fontsize=8, color="#666")
    plt.tight_layout(rect=[0, 0.02, 1, 0.95])
    os.makedirs(os.path.dirname(FIG), exist_ok=True)
    plt.savefig(FIG, dpi=150)
    print(f"\nWrote {FIG}")


if __name__ == "__main__":
    main()
