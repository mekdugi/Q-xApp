#!/usr/bin/env python3
import argparse, csv, importlib.util, sys, tempfile
from pathlib import Path

out = Path(__file__).resolve().parent
src = out.parent
code = (src / "figure_style.py").read_text()

def patch(old, new):
    global code
    assert code.count(old) == 1, old
    code = code.replace(old, new)

patch("for method in [PRI, NEG, HEUR, LS, Q8, Q32, Q16, EX]:",
      "for method in [PRI, NEG, HEUR, LS, Q16, EX]:")
patch("for method in [Q32, Q16, Q8, LS, HEUR, PRI]:",
      "for method in [Q16, LS, HEUR, PRI]:")
patch('''        ax.text(xc-.012, y+.23, f"{y:.1f}%", ha="right", va="bottom",
                fontsize=12.0, color=color, zorder=9)
''', '''        if method == Q16:
            ax.text(xc-.012, y+.23, f"{value(rows, EX):.1f}%", ha="right", va="bottom",
                    fontsize=12.0, color=COLORS[EX], zorder=9)
            ax.text(xc-.012, y-.23, f"{y:.1f}%", ha="right", va="top",
                    fontsize=12.0, color=COLORS[Q16], zorder=9)
            continue
        ax.text(xc-.012, y+.23, f"{y:.1f}%", ha="right", va="bottom",
                fontsize=12.0, color=color, zorder=9)
''')
patch("fig = plt.figure(figsize=(12.8, 7.2))", "fig = plt.figure(figsize=(12.8, 6.1))")
patch("ax = fig.add_axes([.087, .285, .892, .685])", "ax = fig.add_axes([.087, .150, .892, .815])")
patch("coord_y, reexec_y = 60.0, 54.5", "coord_y, reexec_y = 58.5, 52.3")

head, rest = code.split("    # Pack the three legend groups", 1)
_, tail = rest.split("    for ext, kwargs in", 1)
legend_code = '''    # Legend inside the empty lower-right region of the axes.
    groups = [
        ("Quantum pool", [Q16], ["Q-xApp"]),
        ("Classical pools", [EX, LS, HEUR],
         ["Exact top-utility pool", "Pair-swap refinement\\n+ neighbor pool", "Sequential greedy\\n+ neighbor pool"]),
        ("ConMit baselines", [PRI, NEG], ["Fixed-priority", "Negotiation-based"]),
    ]
    pos = ax.get_position()
    y_frac = lambda y: (y - ymin) / (101.5 - ymin)
    y0, y1 = y_frac(56.8), y_frac(69.2)
    legend_panel = fig.add_axes([0, pos.y0 + y0 * pos.height, 1, (y1 - y0) * pos.height])
    legend_panel.set_axis_off()
    legends = []
    for index, (title, methods, labels) in enumerate(groups):
        legend = legend_panel.legend([legend_handle(m) for m in methods], labels, title=title,
                            bbox_to_anchor=(0, .93), bbox_transform=legend_panel.transAxes,
                            loc="upper left", frameon=False,
                            borderaxespad=0, handlelength=3.0, handletextpad=.8,
                            labelspacing=.25, fontsize=10.6, title_fontsize=11.2,
                            alignment="left")
        if index < len(groups)-1:
            legend_panel.add_artist(legend)
        legends.append(legend)
        legend.get_title().set_color("#222222")
        legend.get_title().set_fontweight("bold")
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    widths = [legend.get_window_extent(renderer).width / fig.bbox.width for legend in legends]
    gap, padding = .030, .016
    panel_width = sum(widths) + 2 * gap + 2 * padding
    ax_x = lambda d: pos.x0 + (d + .03) / 1.042 * pos.width
    right = ax_x(1.0) - .012
    heights = [legend.get_window_extent(renderer).height / fig.bbox.height for legend in legends]
    panel_height = max(heights) / .84
    bottom = pos.y0 + y_frac(55.3) * pos.height
    legend_panel.set_position([right - panel_width, bottom, panel_width, panel_height])
    legend_panel.add_patch(FancyBboxPatch((0, 0), 1, 1,
                          boxstyle="round,pad=0.001,rounding_size=0.025",
                          transform=legend_panel.transAxes, linewidth=1.0,
                          edgecolor="#AEB7C1", facecolor="#FCFCFD", clip_on=False))
    cursor = padding
    for index, (legend, width) in enumerate(zip(legends, widths)):
        legend.set_bbox_to_anchor((cursor/panel_width, .93), transform=legend_panel.transAxes)
        if index < len(legends)-1:
            x = (cursor+width+gap/2) / panel_width
            legend_panel.plot([x,x], [.13,.87], transform=legend_panel.transAxes,
                              color="#D3D9E0", linewidth=.85, clip_on=False)
        cursor += width + gap
    OUT.mkdir(exist_ok=True)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    panel_box = legend_panel.get_window_extent(renderer)
    ax_box = ax.get_window_extent(renderer)
    assert panel_box.x0 > ax_box.x0 and panel_box.x1 < ax_box.x1, "Legend leaves the axes"
    for legend in legends:
        bounds = legend.get_window_extent(renderer)
        assert bounds.x0 > panel_box.x0 and bounds.x1 < panel_box.x1
        assert bounds.y0 > panel_box.y0 and bounds.y1 < panel_box.y1
'''
code = head + legend_code + "    for ext, kwargs in" + tail
patch('fig.savefig(OUT / "preview.png", dpi=170)', 'fig.savefig(OUT / "preview.png", dpi=110)')

out.mkdir(parents=True, exist_ok=True)
mod_path = Path(tempfile.mkdtemp()) / "figure_style_p16.py"
mod_path.write_text(code)
spec = importlib.util.spec_from_file_location("figure_style_p16", mod_path)
style = importlib.util.module_from_spec(spec); spec.loader.exec_module(style)
style.OUT, style.NAME = out, "pool16"

with (src / "output/Fig5_coordination_data.csv").open(newline="") as f:
    rows = list(csv.DictReader(f))
rows = [r for r in rows if r["method_key"] not in (style.Q8, style.Q32)]
with (out / "pool16_data.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows:
    for k in ("L_position", "mean_percent", "ci95_lower", "ci95_upper"):
        r[k] = float(r[k])
assert len({r["method_key"] for r in rows}) == 6
parser = argparse.ArgumentParser()
parser.add_argument("--data-layout", action="store_true",
                    help="Render directly from the CSV using the original Matplotlib layout.")
if parser.parse_args().data_layout:
    style.plot(rows, ymin=50.)
else:
    sys.path.insert(0, str(src.parent))
    from export_formats import export_artwork
    export_artwork(out, "pool16")
for m in (style.Q16, style.EX, style.LS, style.HEUR, style.PRI, style.NEG):
    final = 9. if m == style.NEG else 1.5
    print(f"{m:28s} L=1 {style.value(rows, m, 1.):.3f}  final {style.value(rows, m, final):.3f}")
