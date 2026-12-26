"""HDVS-BMCS publication plots, including supplementary E1.

Use in results/publication_final beside the existing Data/RQ1 ... Data/RQ4
folders. Run python publication_figures_updated_shortfigures.py or use --help for individual RQs.
Writes the original PDF/PNG names to Figures and dimensions to Notes.
Inputs are CSV files only. E3d uses the separate recovery receipt CSV.
"""
from pathlib import Path
import argparse, csv, json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MaxNLocator
from matplotlib.legend_handler import HandlerTuple

O = Path(__file__).resolve().parent
F = O / 'Figures'
FIGS = []

# Use the project style module if present, with equivalent defaults otherwise.
if (O / 'publication_style.py').is_file():
    from publication_style import COLORS, MARKERS, LINES, STAGES, apply, polish
else:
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

FONT = next((f for f in ('Liberation Serif','Times New Roman','STIXGeneral')
             if f in {entry.name for entry in font_manager.fontManager.ttflist}), 'STIXGeneral')
font = FONT
apply()
plt.rcParams.update({
    'font.family': font, 'axes.labelsize': 8.2, 'axes.titlesize': 8.2,
    'font.size': 8, 'axes.labelpad': 1.3, 'legend.fontsize': 8,
    'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'lines.linewidth': 1.0, 'lines.markersize': 3.2,
    'errorbar.capsize': 1.1, 'legend.handletextpad': 0.32,
    'legend.columnspacing': 0.8, 'legend.borderaxespad': 0,
    'legend.borderpad': 0.1, 'lines.dash_capstyle':'round',
    'legend.frameon':False
})
COLORS['HDVS'] = COLORS['HDVS-BMCS'] = '#00664e'
COLORS['TPV-V'] = COLORS['TPV (normalized)'] = COLORS['TPV-D'] = '#3179b4'
LINES['TPV (normalized)'] = '--'


def data(rq, name):
    path = O / 'Data' / f'RQ{rq}' / name
    if not path.is_file():
        raise FileNotFoundError(f"Missing publication input: {path}")
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def add(fig, name):
    # Fixed canvas keeps text at the same physical size for all main figures.
    F.mkdir(parents=True, exist_ok=True)
    for ax in fig.axes:
        ax.tick_params(pad=1.3, length=2.1)
    fig.canvas.draw()
    bb = fig.get_tightbbox(fig.canvas.get_renderer())
    w, h = fig.get_size_inches()
    if bb.x0 < -.01 or bb.y0 < -.01 or bb.x1 > w+.01 or bb.y1 > h+.01:
        print(f"Warning: check {name} for clipping. Proof font is Liberation Serif.")
    for ext in ('pdf','png'):
        fig.savefig(F / (name+'.'+ext), dpi=300, bbox_inches=None)
    FIGS.append(dict(figure=name.split('_')[0],name=name,width_in=float(w),height_in=float(h)))
    print('Saved', name, '(PDF and PNG)')
    plt.close(fig)

def column(height):
    return plt.figure(figsize=(251 / 72, height / 72), dpi=144)

def rect(fig, x, y, w, h):
    height = fig.get_figheight()*72
    return fig.add_axes([x/251, (height-y-h)/height, w/251, h/height])

def header(ax, title):
    # Horizontal panel headings carry the y quantity and unit.
    ax.set_ylabel('')
    ax.set_title(title, fontsize=8.2, loc='center', pad=3)

def legendrow(fig,items,cols,y):
    height = fig.get_figheight()*72
    fig.legend(handles=items, loc='upper center', bbox_to_anchor=(0.5, 1-y/height),
               ncol=cols, frameon=False, handlelength=1.28)


def proxy(name,label=None,hollow=False):return Line2D([],[],color=COLORS[name],marker=MARKERS[name],linestyle=LINES[name],markerfacecolor='white' if hollow else COLORS[name],label=label or name,markersize=3.5)
def error(ax,rows,key,path,label=None,scale=1,categorical=False,hollow=False,ls=None):
 rows=sorted(rows,key=lambda r:float(r[key]));x=list(range(len(rows))) if categorical else [float(r[key]) for r in rows];y=[float(r['median'])/scale for r in rows]
 err=[[max(0,(float(r['median'])-float(r['Q1']))/scale) for r in rows],[max(0,(float(r['Q3'])-float(r['median']))/scale) for r in rows]]
 ax.errorbar(x,y,yerr=err,color=COLORS[path],marker=MARKERS[path],linestyle=ls or LINES[path],label=label or path,markerfacecolor='white' if hollow else COLORS[path],markeredgewidth=.9,elinewidth=.8,clip_on=False)
 if categorical:ax.set_xticks(x,[f'{float(r[key]):g}' for r in rows])
 else:ax.set_xticks(x)
 polish(ax)
def e1():
 fig,axs=plt.subplots(1,3,figsize=(7.16,2.08));fig.subplots_adjust(left=.085,right=.98,top=.81,bottom=.23,wspace=.43)
 a,b,c=axs;rows=data(1,'E1a_Numerical.csv');paths=[('independent_reference','Reference','o',-.36,'#222222'),('HDVS_subscriber','Subscriber','^',-.12,'#6B6B6B'),('HDVS_enclave','Enclave','s',.12,'#7B5B8C'),('MOCV','On-chain','D',.36,'#A36E2D')]
 for path,label,mark,offset,color in paths:
  for r in rows:
   if r['numerical_path']!=path:continue
   x=(int(r['sensing_row'])-1)*6+int(r['publisher_index'])-1
   a.plot(x+offset,float(r['score_percent']),marker=mark,color=color,linestyle='none',markersize=3.5,markerfacecolor=color if int(r['acceptance']) else 'white',markeredgewidth=.9,clip_on=False)
 a.set(xticks=range(12),xticklabels=[str(i) for i in range(1,7)]*2,ylim=(0,103),xlim=(-.6,11.6),yticks=[0,50,100],xlabel='Publisher (rows 1 and 2)',ylabel='Similarity score (%)');a.axvline(5.5,color='.8',lw=.6)
 handles=[Line2D([],[],color=color,marker=mark,linestyle='none',label=label,markersize=4) for _,label,mark,_,color in paths]
 for ax,file,ylab in [(b,'E1b_Recall.csv','Recall (%)'),(c,'E1c_FPR.csv','False-positive rate (%)')]:
  rr=data(1,file)
  for count,mark,color,ls in [(1,'o','#333333','-'),(2,'s','#888888','--')]:
   vs=sorted([r for r in rr if int(r['affected'])==count and r['value'] not in ['UNDEFINED','UNAVAILABLE','N/A','']],key=lambda r:float(r['amplitude']))
   x=[float(r['amplitude']) for r in vs];y=[100*float(r['value']) for r in vs]
   ax.errorbar(x,y,yerr=[[max(0,v-100*float(r['CI_lower'])) for v,r in zip(y,vs)],[max(0,100*float(r['CI_upper'])-v) for v,r in zip(y,vs)]],color=color,marker=mark,linestyle=ls,markerfacecolor='white' if count==2 else color,markersize=4,lw=1.3,capsize=2,clip_on=False)
  if file=='E1c_FPR.csv':
   control=next(r for r in rr if float(r['amplitude'])==0);ax.errorbar([0],[100*float(control['value'])],yerr=[[100*(float(control['value'])-float(control['CI_lower']))],[100*(float(control['CI_upper'])-float(control['value']))]],fmt='o',color='#333333',markerfacecolor='white',clip_on=False)
  ax.set(xlim=(-.3,8.35),xticks=[0,1,2,3,4,8],ylim=(0,5) if file=='E1c_FPR.csv' else (0,103),xlabel='Injected bias (scaled units)',ylabel=ylab)
  ax.set_yticks([0,1,2,3,4,5] if file=='E1c_FPR.csv' else [0,50,100])
 handles.extend([Line2D([],[],color='#333333',marker='o',linestyle='-',label='1 affected publisher'),Line2D([],[],color='#888888',marker='s',linestyle='--',markerfacecolor='white',label='2 affected publishers')])
 fig.legend(handles=handles,ncol=6,loc='upper center',bbox_to_anchor=(.5,.995),frameon=False,fontsize=8,handlelength=1.3,handletextpad=.35,columnspacing=.65,borderaxespad=.1)
 for ax,letter in zip(axs,['(a)','(b)','(c)']):ax.set_title(letter,loc='left',pad=2);polish(ax)
 add(fig,'E1_validation_correctness')
def e2():
 H=108
 fig=column(H)
 a,b=axs=[rect(fig,11,26,105,60),rect(fig,139,26,107,60)]
 liab=data(1,'E2a_Liability.csv');rewards=data(1,'E2b_Rewards.csv')
 colors=[STAGES[0],STAGES[2],'#3983A6']
 keys=['ordinary_sensing_wei_exact_text','additional_liability_wei_exact_text',
       'verification_tariff_wei_exact_text']
 for corrected,offset,hatch in [(False,-.18,''),(True,.18,'///')]:
  rs=sorted([r for r in liab if (r['task_scenario']=='corrected')==corrected],
            key=lambda r:int(r['participant_index']))
  x=[int(r['participant_index'])+offset for r in rs]
  bottom=np.zeros(len(rs))
  for key,color in zip(keys,colors):
   y=np.array([int(r[key])/1e6 for r in rs])
   fee=(key=='verification_tariff_wei_exact_text')
   # Skip zero-height components, which otherwise draw unwanted borders.
   mask=y>0
   a.bar(np.array(x)[mask],y[mask],bottom=bottom[mask],width=.32,
         color=color,edgecolor='#404040',hatch='' if fee else hatch,
         lw=.15 if fee else .6,zorder=4 if fee else 3)
   if fee:
    for xx,base,value in zip(x,bottom,y):
     if value:
      a.annotate(rf'$F_V={value:g}$',xy=(xx+.14,base+value/2),
                 xytext=(7,5),textcoords='offset points',
                 ha='left',va='center',fontsize=8,
                 arrowprops=dict(arrowstyle='-',color='#404040',lw=.65,
                                 shrinkA=0,shrinkB=0),
                 zorder=5)
   bottom+=y
  for r,v in zip(rs,bottom):
   assert abs(v-int(r['plotted_total_wei_exact_text'])/1e6)<1e-10
  rr=sorted([r for r in rewards if (r['task_scenario']=='corrected')==corrected],
            key=lambda r:int(r['participant_index']))
  b.bar([int(r['participant_index'])+offset for r in rr],
        [int(r['reward_wei_exact_text'])/1e6 for r in rr],width=.32,
        color='.65' if not corrected else 'white',edgecolor='#404040',hatch=hatch,lw=.6)
 a.set(xticks=[1,2,3],xlabel='Subscriber',ylabel='Payment (million wei)',
       ylim=(0,max(int(r['plotted_total_wei_exact_text']) for r in liab)/1e6*1.1))
 b.set(xticks=range(1,7),xlabel='Publisher',ylabel='Reward (million wei)',
       ylim=(0,max(int(r['reward_wei_exact_text']) for r in rewards)/1e6*1.1))
 for ax,letter in zip(axs,['(a)','(b)']):
  polish(ax);ax.yaxis.set_major_locator(MaxNLocator(4))
 handles=[Patch(facecolor=c,edgecolor='.3',label=l)
          for c,l in zip(colors,['Sensing payment','Additional compensation','Verification charge'])]
 handles += [Patch(facecolor='.65',edgecolor='.3',label='Honest task'),
             Patch(facecolor='white',edgecolor='.3',hatch='///',label='Corrected task')]
 a.set_ylim(0, 7.2)
 a.set_yticks([0, 2, 4, 6])
 a.grid(axis='y', visible=False)
 b.set_ylim(0, 3)
 b.set_yticks([0, 1, 2, 3])
 header(a,'(a) Payment (million wei)')
 header(b,'(b) Reward (million wei)')
 for handle,label in zip(handles,['Sensing','Compensation','Fee','Honest','Corrected']):
     handle.set_label(label)
 fig.legend(handles=handles,ncol=5,loc='upper center',bbox_to_anchor=(.5,1-1/H),handlelength=1.15,
            handletextpad=.3,columnspacing=.8)
 add(fig,'E2_financial_accountability')
def e3():
 H=118
 fig=column(H)
 a,b,c=axs=[rect(fig,x,36,61,60) for x in [17.5,97,181]]
 labels=['Total setup','Task-wide group','Publisher-specific groups'];rolecolors=['#333333','#777777','#848484'];markers=['o','s','^'];styles=['-','--','-.']
 upper=0
 for ax,file in [(a,'E3a_Publishers.csv'),(b,'E3b_Subscribers.csv')]:
  rr=data(2,file)
  for i,label in enumerate(labels):
   rs=sorted([r for r in rr if (('total' in r['series'].lower()) if i==0 else ('task' in r['series'].lower()) if i==1 else ('publisher' in r['series'].lower()))],key=lambda r:float(r['x']));assert rs
   x=[float(r['x']) for r in rs];y=[float(r['median']) for r in rs];ax.errorbar(x,y,yerr=[[v-float(r['Q1']) for v,r in zip(y,rs)],[float(r['Q3'])-v for v,r in zip(y,rs)]],color=rolecolors[i],marker=markers[i],linestyle=styles[i]);upper=max(upper,max(float(r['Q3']) for r in rs));ax.set_xticks(x)
  if ax is a:ax.set_ylabel('Setup computation (s)')
 for ax in [a,b]:ax.set_ylim(0,upper*1.12);ax.yaxis.set_major_locator(MaxNLocator(3))
 a.set_xlabel('Publishers');b.set_xlabel('Subscribers')
 rr=data(2,'E3c_Evidence.csv')
 for i,label in enumerate(['Publisher','Subscriber','Simulated enclave']):
  rs=sorted([r for r in rr if r['series']==label],key=lambda r:float(r['x']));x=list(range(3));y=[float(r['median']) for r in rs];c.errorbar(x,y,yerr=[[v-float(r['Q1']) for v,r in zip(y,rs)],[float(r['Q3'])-v for v,r in zip(y,rs)]],color=rolecolors[i],marker=markers[i],linestyle=styles[i],label='Enclave (sim.)' if label=='Simulated enclave' else label)
 c.set(xticks=[0, 1, 2], xticklabels=['50', '250', '1000'], xlabel='Sensing values per publisher', ylabel='Time (ms/report)', ylim=(0, None))
 for ax,lab in zip([a,b,c],['(a) Setup (s)','(b) Setup (s)','(c) Time (ms/report)']):
     header(ax,lab)
     polish(ax)
 a.set(ylim=(0,165),yticks=[0,50,100,150],xlim=(4,32))
 b.set(ylim=(0,40),yticks=[0,10,20,30,40],xlim=(.65,5.35))
 c.set(ylim=(0,1250),yticks=[0,400,800,1200],xlabel='Values/pub.',xlim=(-.2,2.25))

 for y,tag,names in [(1,'(a,b)', ['Total setup','Task-wide group','Publisher groups']),
                     (12,'(c)', ['Publisher','Subscriber','Simulated enclave'])]:
     fig.text(.016,1-(y+4.8)/H,tag,ha='left',va='center',fontsize=8)
     fig.legend(handles=[Line2D([],[],color=rolecolors[i],marker=markers[i],linestyle=styles[i],label=l) for i,l in enumerate(names)],
                loc='upper left',bbox_to_anchor=(.103,1-y/H),ncol=3,handlelength=1.5,columnspacing=.8)
 add(fig,'E3_confidentiality_authentication_overhead')
 # E3(d) is exported separately to retain the single-column layout.
 e3d()

def e3d():
 # Measured RQ1.3-gdh-c3-HDVS-i0, attempt-001 (false publisher challenge).
 # Source: HDVS_BMCS_Source_Review(20261212-194710).zip,
 # review/RQ1_Public_Records.jsonl, zero-based record 550, transaction receipts.
 # SHA-256 of that record's decoded text:
 # eeb404547bc8e311a45ca0c7db957ff1d5752e36ab153b0e6966b2d88d44fb59
 # Only successful receipts from the five RQ2 setup function families and
 # the two dispute transactions are included. Initial reservation/subscription
 # includes admission and deposit accounting; subsequent DH resubmission uses
 # the same entry points but the zero-deposit rekey branches. The replacement
 # publisher was already funded and reserved during the initial attempt.
 # Actual configuration: two selected publishers and two subscribers before
 # and after replacement; four publishers reserve initially (two spare).
 # Initial BRSC registration, task creation and selection (as in RQ2) are excluded.
 # No estimates, hypothetical transactions or separately aggregated medians.
 # Use the per-transaction CSV exported from the original successful receipts.
 # It includes transaction hashes, function selectors, gas, status, workload,
 # setup attempt and exact archive/record references for auditability.
 rows=data(2,'E3d_Setup_Recovery_Gas.csv')
 phases=['Rejected initial setup','Dispute resolution','Key re-establishment']
 families=[
     ('reservePublisherWithDH',),
     ('subscribeWithDH',),
     ('registerEnclaveDH',),
     ('commitGroupInformation',),
     ('activateSetup',),
     ('keyGenerationChallenge','keyResolver'),
 ]
 assert rows and {r['phase'] for r in rows}==set(phases)
 assert len({r['transaction_hash'] for r in rows})==len(rows)
 assert all(int(r['receipt_status'])==1 and int(r['gas_used'])>0 for r in rows)
 assert {r['trial_id'] for r in rows}=={'RQ1.3-gdh-c3-HDVS-i0'}
 assert len({(r['NRP'],r['NS']) for r in rows})==1
 assert all(r['function'] in {fn for family in families for fn in family} for r in rows)
 # Guards check operation completeness, not any hard-coded gas measurements.
 assert [sum(r['phase']==p for r in rows) for p in phases]==[8,2,7]
 assert all(r['function'] in families[-1] for r in rows if r['phase']==phases[1])
 assert all(r['function'] not in families[-1] for r in rows if r['phase']!=phases[1])
 assert all(int(r['value_wei'])==0 for r in rows if r['phase']==phases[2])
 values=[[sum(int(r['gas_used']) for r in rows
              if r['phase']==phase and r['function'] in family)
          for family in families] for phase in phases]
 nrp,ns=int(rows[0]['NRP']),int(rows[0]['NS'])
 reservations=sum(r['phase']==phases[0] and r['function']=='reservePublisherWithDH' for r in rows)
 fresh_publishers=sum(r['phase']==phases[2] and r['function']=='reservePublisherWithDH' for r in rows)
 assert fresh_publishers==nrp and reservations==nrp+int(rows[0]['initial_replacement_reserves'])
 assert sum(r['phase']==phases[2] and r['function']=='subscribeWithDH' for r in rows)==ns
 glabel = ['Publisher admission/DH','Subscriber admission/DH','Enclave DH','Group commitments','Activation','Dispute resolution']
 shades = ['#777777', '#BBBBBB', '#D5D5D5', STAGES[1], STAGES[2], '#7B5B8C']
 hatches = ['', '///', '...', 'xx', '', '\\']
 fig=column(130)
 d=rect(fig,9,17,229,60)
 names=[f'Rejected initial setup ({reservations} publisher reservations)',
        'Dispute resolution',
        f'Key re-establishment ({fresh_publishers} fresh publisher keys)']
 for y,row,name in zip([2.4,1.3,.2],values,names):
  left=0
  for component,(g,color,h) in enumerate(zip(row,shades,hatches)):
   if g:
    d.barh(y,g/1e6,left=left/1e6,height=.35,color=color,
           edgecolor='.3',lw=.3 if component==4 else .5,hatch=h,zorder=3)
    left+=g
  d.text(0,y+.275,name,ha='left',va='bottom',fontsize=8)
  d.text(left/1e6+.055,y,f'{left/1e6:.3f}',ha='left',va='center',fontsize=8)
 d.set(xlim=(0,4.2),ylim=(-.24,2.90),yticks=[],xticks=[0,1,2,3,4],
       xlabel=r'Gas consumption ($\times10^6$)')
 d.set_title(f'{nrp} selected publishers and {ns} subscribers',loc='left',pad=6,fontsize=8)
 d.spines['left'].set_visible(False)
 d.tick_params(axis='x',width=.6,length=3,pad=2)
 d.grid(axis='x',color='.89',linewidth=.45);d.set_axisbelow(True)
 fig.legend(handles=[Patch(facecolor=x,edgecolor='.3',lw=.5,hatch=h,label=l)
                     for x,h,l in zip(shades,hatches,glabel)],
            loc='lower center',bbox_to_anchor=(.5,.015),ncol=2,
            frameon=False,fontsize=8,handlelength=1.6,handletextpad=.45,
            columnspacing=1.4,labelspacing=.16,borderaxespad=.15)
 add(fig,'E3d_setup_gas_breakdown')
def e4():
 fig=column(108)
 axs=[rect(fig,x,26,50,60) for x in [16.5,73.5,140,197]]
 time=data(3,'E4_Time_Summary.csv');gas=data(3,'E4_Gas_Summary.csv')
 for i,ax in enumerate(axs):
  rows=time if i<2 else gas;volume=i%2==0;rr=[r for r in rows if int(r['NRP'])==6] if volume else [r for r in rows if int(r['NDP'])==250];key='NDP' if volume else 'NRP'
  for original,path in [('MOCV','MOCV'),('HDVS-BMCS','HDVS-BMCS'),('TPV','TPV-V' if i<2 else 'TPV (normalized)')]:
   error(ax,[r for r in rr if r['series']==original],key,path,scale=1 if i<2 else 1e6,categorical=volume,hollow=(i>=2 and original=='TPV'))
   if i>=2 and original in ['HDVS-BMCS','TPV']:
    line=ax.containers[-1].lines[0];line.set_markersize(3.2 if original=='HDVS-BMCS' else 5);line.set_zorder(4 if original=='HDVS-BMCS' else 3)

  ax.set_yscale('log')
  ax.yaxis.set_major_formatter(FuncFormatter(lambda y, pos: f'{y:g}'))
  ax.set_xlabel('Values/pub.' if volume else 'Publishers')
  header(ax, ['(a) Time (s)', '(b) Time (s)', '(c) Gas (10⁶)', '(d) Gas (10⁶)'][i])
  ax.set_yticks([1, 10, 100])
  if not volume:
      ax.tick_params(labelleft=False)
  ax.minorticks_off()
  ax.set_ylim((0.22, 210) if i < 2 else (0.17, 245))
  ax.set_xlim((-.24,2.38) if volume else (4,32))
 legendrow(fig,[proxy('MOCV'), proxy('HDVS-BMCS'), proxy('TPV-V', 'TPV-V (time)'), proxy('TPV (normalized)', 'TPV (norm. gas)', True)], 4, 1)
 add(fig,'E4_primary_validation_efficiency')
def e5():
 H=108
 fig=column(H)
 a=rect(fig,41.5,26,58,60)
 b=rect(fig,118,26,52,60)
 c=rect(fig,190,26,53,60)
 rr=data(3,'E5_Components.csv')
 for i,r in enumerate(rr):
  left=0
  for key,color in zip(['claim','finalization','adjudication'],STAGES):
   v=float(r[key]);a.barh(i,v/1e6,left=left/1e6,color=color,edgecolor='.35',lw=.5,height=.55);left+=v
  assert abs(left-float(r['actual_total']))<1e-6;a.text(left/1e6+.06,i,f'{left/1e6:.3f}',va='center',fontsize=8)
 a.set(yticks=[0,1,2],yticklabels=['Claim only','Match','Mismatch'],xlabel=r'Gas consumption ($\times10^6$)',xlim=(0,3.2),xticks=[0,1,2,3]);a.invert_yaxis()
 rates=data(3,'E5_Frequency_Summary.csv')
 for ax,metric,unit,scale in [(b,'validation_gas',r'Gas per task ($\times10^6$)',1e6),(c,'active_validation_seconds','Task processing time (s)',1)]:
  rows=[r for r in rates if r['metric']==metric]
  for r in rows:r['path']='HDVS'
  error(ax,rows,'adjudication_percent','HDVS',scale=scale,categorical=True);ax.set_xlabel('Adjudicated epochs (%)');ax.set_ylabel(unit);ax.set_ylim(bottom=0);ax.yaxis.set_major_locator(MaxNLocator(3))
 for ax, lab in zip([a,b,c], ['(a) Gas (10⁶)', '(b) Gas/task (10⁶)', '(c) Active time (s)']):
     header(ax,lab)
     polish(ax)
 a.set_xlabel('')
 a.set_xlim(0,4.15)
 a.set_xticks([0,1,2,3,4])
 a.grid(axis='y',visible=False)
 a.grid(axis='x',color='.90',linewidth=.4)
 b.set(ylim=(0,15),yticks=[0,5,10,15])
 c.set(ylim=(0,150),yticks=[0,50,100,150])
 for ax in [b,c]:
     ax.set_xlabel('')
     ax.set_xlim(-.16,4.2)
 fig.text(.724,2/H,'Adjudicated epochs (%)',ha='center',va='bottom',fontsize=8.2)
 legendrow(fig,[Patch(facecolor=x, edgecolor='.3', label=l) for x, l in zip(STAGES, ['Claim submission', 'Ordinary finalization', 'Atomic adjudication'])], 3, 1)
 add(fig,'E5_accountability_overhead')
def e6a():
 # Single-column processing-stage comparison, using the same accepted CSV.
 fig=column(98)
 a=rect(fig,84,14,159,62)
 rows=data(4,'E6a_Elapsed_Stacks.csv')
 order=[(6,'TPV-D'),(6,'HDVS'),(30,'TPV-D'),(30,'HDVS')]
 for y,(nrp,path) in zip([4,3,1,0],order):
  r=next(r for r in rows if int(r['NRP'])==nrp and r['path']==path);left=0
  for key,color in zip(['submission','primary','delivery'],STAGES):
   v=float(r[key]);a.barh(y,v,left=left,height=.67,color=color,edgecolor='.35',lw=.5);left+=v
  assert abs(left-float(r['total']))<1e-8;a.text(left+.07,y,f'{left:.2f}',va='center',fontsize=8)
 a.set(yticks=[4, 3, 1, 0], yticklabels=['6 pubs., TPV-D', '6 pubs., HDVS-BMCS', '30 pubs., TPV-D', '30 pubs., HDVS-BMCS'], xlim=(0, 7.6), xlabel='Processing time (s)')
 polish(a)
 fig.legend(handles=[Patch(facecolor=x, edgecolor='.3', label=l) for x, l in zip(STAGES, ['Submission', 'Validation/recovery', 'Additional delivery'])], loc='upper center', bbox_to_anchor=(0.5, 0.995), ncol=3, frameon=False, fontsize=8, handlelength=1.1, handletextpad=0.3, columnspacing=0.55, borderaxespad=0.1)
 a.grid(axis='y', visible=False)
 a.grid(axis='x', color='.87', linewidth=0.45)
 add(fig,'E6a_processing_stages')

def e6():
 H=108
 fig=column(H)
 axes=[rect(fig,x,26,w,60) for x,w in [(9,47.5),(72.5,44),(128,45),(190,59)]]
 b,c,d,e=axes;s=data(4,'Figure_Summaries.csv')
 for path in ['HDVS','TPV-D']:
  name='HDVS-BMCS' if path=='HDVS' else path
  for metric,hollow,label in [('post_collection_all',False,'total'),('committed_to_all',True,'after submission')]:error(b,[r for r in s if r['path']==path and int(r['NS'])==1 and r['metric']==metric],'NRP',name,label=name+': '+label,hollow=hollow)
 b.set(xlabel='Publishers',ylabel='Processing time (s)',ylim=(0,None),xticks=[6,12,18,24,30])
 for ax,metric,ylabel,scale in [(c,'additional_delivery','Additional delivery (s)',1),(d,'combined_gas',r'Gas consumption ($\times10^6$)',1e6)]:
  for path in ['HDVS','TPV-D']:
   name='HDVS-BMCS' if path=='HDVS' else path;error(ax,[r for r in s if r['path']==path and int(r['NRP'])==6 and r['metric']==metric],'NS',name,scale=scale)
  ax.set(xlabel='Subscribers',ylabel=ylabel,ylim=(0,None),xticks=[1,2,3,4,5]);ax.yaxis.set_major_locator(MaxNLocator(3))
 for path in ['HDVS','TPV-D']:
  for ns in range(1,6):
   rs=[r for r in s if r['path']==path and int(r['NRP'])==6 and int(r['NS'])==ns];get=lambda name:next(r for r in rs if r['metric']==name);base=get('payload_shared_aggregate' if path=='HDVS' else 'payload_publisher_ingress');extra=get('payload_recipient_delivery');x=ns+(-.19 if path=='HDVS' else .19);bottom=float(base['median'])/1024;top=float(extra['median'])/1024
   e.bar(x,bottom,width=.34,color=COLORS['HDVS' if path=='HDVS' else 'TPV-D'],edgecolor='.3',hatch='//' if path=='HDVS' else '..',lw=.4)
   if top:e.bar(x,top,bottom=bottom,width=.34,color='#BFD8E5',edgecolor='.3',hatch='xx',lw=.4)
   assert abs(bottom+top-float(get('payload_total')['median'])/1024)<1e-8
   total=get('payload_total');e.errorbar([x],[float(total['median'])/1024],yerr=[[max(0,(float(total['median'])-float(total['Q1']))/1024)],[max(0,(float(total['Q3'])-float(total['median']))/1024)]],color='#333333',capsize=1,linewidth=.6)
   e.text(x,bottom+top+6,f"{float(get('objects_total')['median']):g}",ha='center',fontsize=8)
 e.set(xlabel='Subscribers',ylabel='Published data (KiB)',xticks=range(1,6),ylim=(0,215));e.yaxis.set_major_locator(MaxNLocator(3))
 for ax, lab in zip(axes, ['(a) Time (s)', '(b) Delivery (s)', '(c) Gas (10⁶)', '(d) Size (KiB)']):
     header(ax,lab)
     polish(ax)
 b.set(yticks=[0, 2, 4, 6], xlim=(4,32), ylim=(0,7.1))
 c.set(ylim=(-.045,1.0), yticks=[0,.3,.6,.9], xlim=(.65,5.35))
 d.set(ylim=(0,2.06),yticks=[0,1,2], xlim=(.65,5.35))
 e.set(yticks=[0,80,160],ylim=(0,215),xlim=(.42,5.58))
 # Pair each line symbol with its corresponding evidence bar.
 handles = [(proxy('HDVS-BMCS'), Patch(facecolor=COLORS['HDVS'],hatch='//',edgecolor='.2',lw=.4)),
            (proxy('TPV-D'), Patch(facecolor=COLORS['TPV-D'],hatch='..',edgecolor='.2',lw=.4)),
            Patch(facecolor='#BFD8E5',hatch='xx',edgecolor='.2',lw=.4)]
 fig.legend(handles, ['HDVS-BMCS', 'TPV-D', 'TPV-D delivery'],ncol=3,loc='upper center',
            bbox_to_anchor=(.5,1-1/H), handler_map={tuple: HandlerTuple(ndivide=None, pad=.3)},
            handlelength=3.0, columnspacing=1.3)
 add(fig,'E6_data_utilization_scalability')
def e7():
 fig=column(108)
 axs=[rect(fig,x,26,65,60) for x in [9,93,179]]
 s=data(4,'Epoch_Summaries.csv')
 for i,(ax,metric,lab,scale) in enumerate(zip(axs,['first_use','submission_gas','submission_transactions'],['Processing time (s)',r'Gas consumption ($\times10^6$)','Transactions'],[1,1e6,1])):
  for path,name in [('HDVS','HDVS-BMCS'),('MOCV','MOCV')]:error(ax,[r for r in s if r['path']==path and r['metric']==metric],'NE',name,scale=scale)
  ax.set(xlabel='Number of epochs',ylabel=lab,xticks=[1,5,10,20],ylim=(0,None));ax.yaxis.set_major_locator(MaxNLocator(4))
  if i>0:
   r=next(r for r in s if r['path']=='MOCV' and int(r['NE'])==1 and r['metric']==metric);ax.plot(1,float(r['median'])/scale,'o',mfc='white',mec=COLORS['MOCV'],ms=4.5,zorder=6)
 for ax,lab in zip(axs, ['(a) Time (s)', '(b) Gas (10⁶)', '(c) Transactions']):
     header(ax,lab)
     ax.set_xlabel('Epochs')
     ax.set_xlim(-.7,21.5)
 axs[0].set(yticks=[0,2,4,6,8],ylim=(0,8.5))
 axs[1].set(yticks=[0,10,20],ylim=(0,22))
 axs[2].set(yticks=[0,40,80,120],ylim=(0,132))
 legendrow(fig,[proxy('HDVS-BMCS'), proxy('MOCV')], 2, 1)
 add(fig,'E7_epoch_submission_scalability')

def figures():
    FIGS.clear()
    for fn in (e1,e2,e3,e4,e5,e6a,e6,e7):
        fn()  # e3 also writes the separate E3d receipt breakdown.
    notes = O / 'Notes'
    notes.mkdir(parents=True,exist_ok=True)
    dimensions = dict(font_family=FONT,axis_labels_pt=8.2,ticks_pt=8,legends_pt=8,
                      panel_identifiers_pt=8.2,numerical_annotations_pt=8,
                      line_width_pt=1.0,markers_pt=3.2,figures=FIGS)
    (notes/'figure_dimensions.json').write_text(json.dumps(dimensions,indent=2)+'\n',encoding='utf-8')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Regenerate publication figures from Data/RQ1 through Data/RQ4.')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--rq1-only', action='store_true', help='E1 and E2')
    modes.add_argument('--rq2-only', action='store_true', help='E3 and E3d')
    modes.add_argument('--e3d-only', action='store_true', help='E3d only')
    modes.add_argument('--rq3-only', action='store_true', help='E4 and E5')
    modes.add_argument('--rq4-only', action='store_true', help='E6a, E6 and E7')
    args = parser.parse_args()
    # Prepare the output paths before rendering E1, including on a fresh checkout.
    F.mkdir(parents=True, exist_ok=True)
    (O / 'Notes').mkdir(parents=True, exist_ok=True)
    print(f"Saving figures to {F}")
    if args.rq1_only:
        e1()
        e2()
    elif args.rq2_only:
        e3()
    elif args.e3d_only:
        e3d()
    elif args.rq3_only:
        e4()
        e5()
    elif args.rq4_only:
        e6a()
        e6()
        e7()
    else:
        figures()
