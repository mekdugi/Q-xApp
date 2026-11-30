from pathlib import Path
import csv
import argparse
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.image as mpimg
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'figures'
METHODS = ['UE-order', 'Local search', 'Q-xApp', 'Hungarian']
DISPLAY_NAMES = {'UE-order': 'Sequential greedy', 'Local search': 'Pair-swap refinement'}
COLORS = ['#DADADA', '#BFBFBF', '#707070', '#A0A0A0']
HATCHES = ['/', '\\', '', '.']
CASES = [('TS', 'Traffic steering', '4 UEs × 3 O-RUs', '#D7191C'),
         ('QoS', 'QoS-based resource optimization', '2 UEs × 4 DRBs', '#009543'),
         ('NES', 'Network energy saving', '4 UEs × 2 active O-RUs', '#3425D6')]
BACKGROUNDS = {'TS': '#FDF2F2', 'QoS': '#F3FAF3', 'NES': '#F2F7FB'}
STRIP_HEIGHT = 2.60
LABEL_MARGIN = .36
CASE_LABELS = {'TS': 'Traffic steering',
               'QoS': 'QoS-based\nresource optimization',
               'NES': 'Network energy saving'}
HORIZONTAL_SCALE = .8
RIGHT_EDGE = .989
plt.rcParams.update({'font.family':'DejaVu Sans', 'font.size':10,
                     'pdf.fonttype':42, 'ps.fonttype':42, 'svg.fonttype':'none',
                     'axes.linewidth':0.75, 'xtick.major.width':0.7,
                     'ytick.major.width':0.7, 'savefig.facecolor':'white',
                     'hatch.linewidth':0.65})


def draw_strip(fig, data, bottom=0., height=1., show_labels=False):
    y = lambda inches: bottom + height * inches / STRIP_HEIGHT
    x = lambda original: RIGHT_EDGE + HORIZONTAL_SCALE * (original - .975)
    fig.text(x(.525), y(2.47), 'Assignment performance',
             ha='center', va='top', fontsize=15, fontweight='bold')
    handles = [Patch(facecolor=color, edgecolor='#404040', linewidth=.7,
                     hatch=hatch, label=DISPLAY_NAMES.get(method, method))
               for method,color,hatch in zip(METHODS,COLORS,HATCHES)]
    legend = fig.legend(handles=handles, loc='center left',
                        bbox_to_anchor=(.005,y(1.20)), bbox_transform=fig.transFigure,
                        fontsize=13.5, ncol=1, frameon=True, fancybox=False,
                        edgecolor='#9BA0A6', facecolor='white', framealpha=1,
                        handlelength=1.1, handleheight=1.5, handletextpad=.45,
                        labelspacing=.8, borderpad=.55, borderaxespad=0)
    legend.get_frame().set_linewidth(.8)
    for i,(case,title,shape,title_color) in enumerate(CASES):
        ax = fig.add_axes([x(.07+i*.315), y(.31), .275*HORIZONTAL_SCALE,
                           height*1.78/STRIP_HEIGHT])
        ax.set_facecolor(BACKGROUNDS[case])
        rows = [data[case,method] for method in METHODS]
        vals = np.array([float(r['mean_percent']) for r in rows])
        bars = ax.bar(np.arange(4), vals-90., bottom=90., width=.86, color=COLORS,
                       edgecolor='#404040', linewidth=.7, zorder=3)
        for bar,hatch in zip(bars,HATCHES):
            bar.set_hatch(hatch)
        for j,value in enumerate(vals):
            ax.text(j, value-.20, f'{value:.2f}',ha='center',va='top',fontsize=12,
                    color='white' if j == 2 else '#151515',
                    bbox=dict(facecolor=COLORS[j],edgecolor='none',pad=.15)
                    if HATCHES[j] else None)
        ax.set_xlim(-.45,3.45)
        ax.set_ylim(90,100)
        ax.set_yticks([90,92,94,96,98,100])
        ax.set_xticks([])
        ax.tick_params(axis='y',labelsize=11,length=3)
        ax.set_axisbelow(True)
        ax.grid(axis='y',color='#DDE0E4',linewidth=.65)
        ax.spines[['top','right']].set_visible(False)
        if i == 0:
            ax.set_ylabel('Utility / local optimum (%)', fontsize=13, labelpad=8)
        else:
            ax.tick_params(axis='y',labelleft=False)
        if show_labels:
            ax.text(.5, -.055, CASE_LABELS[case], transform=ax.transAxes,
                    ha='center', va='top', fontsize=13, linespacing=1.15,
                    color='#151515')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--variant', choices=['both', 'unlabeled', 'labeled'],
                        default='both')
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    rows = list(csv.DictReader((ROOT/'results/assignment_performance_summary.csv').open()))
    data = {(r['use_case'],r['method']):r for r in rows}
    assert all((case,method) in data for case,_,_,_ in CASES for method in METHODS)
    shown = [data[case,method] for case,_,_,_ in CASES for method in METHODS]
    with (ROOT/'results/local_utility_plot_data.csv').open('w',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(shown[0]))
        writer.writeheader()
        writer.writerows(shown)
    source = mpimg.imread(ROOT/'inputs/fig4_base.png')
    width = source.shape[1]/100.
    original_height = source.shape[0]/100.
    variants = [False, True] if args.variant == 'both' else [args.variant == 'labeled']
    for show_labels in variants:
        margin = LABEL_MARGIN if show_labels else 0.
        suffix = '_labeled' if show_labels else ''
        strip_height = STRIP_HEIGHT + margin
        fig = plt.figure(figsize=(width,strip_height),facecolor='white')
        draw_strip(fig,data,bottom=margin/strip_height,
                   height=STRIP_HEIGHT/strip_height,show_labels=show_labels)
        for ext in ['png','pdf','svg','eps']:
            fig.savefig(OUT/f'fig4_local_utility{suffix}.{ext}',dpi=300)
        plt.close(fig)
        total_height = original_height+strip_height
        fig = plt.figure(figsize=(width,total_height),facecolor='white')
        strip_frac = strip_height/total_height
        original_ax = fig.add_axes([0,strip_frac,1,1-strip_frac])
        original_ax.imshow(source,interpolation='none')
        original_ax.axis('off')
        draw_strip(fig,data,bottom=margin/total_height,
                   height=STRIP_HEIGHT/total_height,show_labels=show_labels)
        fig.savefig(OUT/f'fig4_with_local_utility{suffix}.png',dpi=150)
        fig.savefig(OUT/f'fig4_with_local_utility{suffix}.pdf',dpi=300)
        plt.close(fig)
    print(f'Saved {args.variant} standalone and integrated Fig.4 variants.')


if __name__ == '__main__':
    main()
