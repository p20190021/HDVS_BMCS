"""Shared publication styling at the final physical insertion size."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.text import Text
from matplotlib.ticker import MaxNLocator
COLORS={'HDVS-BMCS':'#007D62','HDVS':'#007D62','TPV-V':'#0072B2','TPV-D':'#0072B2','TPV (normalized)':'#0072B2','MOCV':'#404040'}
MARKERS={'HDVS-BMCS':'^','HDVS':'^','TPV-V':'s','TPV-D':'s','TPV (normalized)':'s','MOCV':'o'}
LINES={'HDVS-BMCS':'-.','HDVS':'-.','TPV-V':'--','TPV-D':'--','TPV (normalized)':'--','MOCV':'-'}
STAGES=['#B8B8B8','#8FB5C9','#D6B168']
FONT='DejaVu Serif'
try:
 font_manager.findfont('Times New Roman',fallback_to_default=False);FONT='Times New Roman'
except ValueError:pass
def apply():
 plt.rcParams.update({'font.family':FONT,'font.size':8,'axes.labelsize':9,'axes.titlesize':9,'xtick.labelsize':8,'ytick.labelsize':8,'legend.fontsize':8,'axes.linewidth':.6,'lines.linewidth':1.3,'lines.markersize':4,'errorbar.capsize':2,'hatch.linewidth':.4,'axes.spines.top':False,'axes.spines.right':False,'axes.facecolor':'white','figure.facecolor':'white','pdf.fonttype':42,'ps.fonttype':42,'mathtext.fontset':'stix','axes.labelpad':3,'legend.handlelength':2.2,'legend.columnspacing':1.1,'legend.handletextpad':.4,'savefig.dpi':300})
def polish(ax):
 ax.grid(axis='y',color='.89',linewidth=.45);ax.set_axisbelow(True);ax.tick_params(width=.6,length=3,pad=2)
def panel(ax,label):ax.set_title(label,loc='left',pad=4)
def save(fig,out,name):
 fig.canvas.draw();bb=fig.get_tightbbox(fig.canvas.get_renderer());w,h=fig.get_size_inches()
 assert bb.x0>=-.01 and bb.y0>=-.01 and bb.x1<=w+.01 and bb.y1<=h+.01,(name,'clipped text',bb,w,h)
 for ext in ['pdf','png']:fig.savefig(Path(out)/(name+'.'+ext),dpi=300)
 return fig
