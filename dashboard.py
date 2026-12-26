from pathlib import Path
import sys, statistics, io, json
from datetime import date, datetime, timedelta
import streamlit as st
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


st.set_page_config(page_title="Fatigue Lab | Dora study", page_icon="◷",layout="wide")
from research_backend import CLOUD,admin,invite,logout
if CLOUD:
    with st.sidebar:
        st.title("Fatigue Lab")
        section=st.radio("Study",["Participant","Researcher admin"])
    if section=="Researcher admin":
        admin()
    else:
        logout()
        invite()
        import auto_activity
        auto_activity.render()
    st.stop()
from Model_Export.predict import load_models, predict, calibrate
models=load_models(ROOT/"Model_Export/models.json")
names={"report":"Rating + time","clock":"Time only","behavior":"Phone use + time","combined":"Rating + phone use + time"}
labels=dict(time="Scheduled hour", fatigue="Current fatigue",minutes="Phone minutes",trend_s="Usage trend",variability_s="Usage variation",zero_use="No phone use",past_mean="Historical mean",rolling3="Last three observations",lag1="Previous hour",cold_start="No usage history")
s=st.session_state
if 'records' not in s: s.records={}
st.markdown("""<style>
.block-container{max-width:1230px;padding-top:3rem}
[data-testid="stMetric"]{padding:14px;border:1px solid #95aaa84d;border-radius:14px}
[data-testid="stMetricValue"]{font-size:1.85rem}
.eyebrow{color:#168578;font-weight:700;letter-spacing:2px;font-size:.78rem}
.hero{background:linear-gradient(120deg,#103444,#076d68);color:white;padding:24px;border-radius:18px;margin:8px 0 15px}
.big{font-size:3.4rem;font-weight:680;line-height:1.35;font-variant-numeric:tabular-nums}
</style>""",unsafe_allow_html=True)

def csv(frame):
    return frame.to_csv(index=False).encode('utf-8-sig')

def reset():
    s.records={}

def evaluate(key, when, rating, bins):
    model=models[key]
    earlier=[(t,r) for t,r in sorted(s.records.items()) if t<when]
    pairs=[(r['x'],r['actual']) for t,r in earlier if r['actual'] is not None and set(model['columns']).issubset(r['x'])]
    offset=calibrate(model,pairs)
    x={'time':when.hour}
    if rating is not None: x['fatigue']=rating
    if bins is not None:
        hist={t:r['x']['minutes'] for t,r in earlier if 'minutes' in r['x']}
        vals=list(hist.values())
        x.update(minutes=sum(bins)/60,trend_s=bins[-1]-bins[0],variability_s=statistics.pstdev(bins),
                 zero_use=int(sum(bins)==0),past_mean=statistics.mean(vals) if vals else None,
                 rolling3=statistics.mean(vals[-3:]) if len(vals)>=3 else None,
                 lag1=hist.get(when-timedelta(hours=1)),cold_start=int(not vals))
    value=predict(model,x,offset)
    effects={'Training baseline':model['intercept']}
    for j,k in enumerate(model['columns']):
        v=x[k] if x[k] is not None else model['median'][j]
        effects[labels[k]+(' (median)' if x[k] is None else '')]=(v-model['mean'][j])*model['beta'][j]/model['scale'][j]
    effects['Personal adjustment']=offset
    assert abs(sum(effects.values())-value)<1e-6
    return dict(x=x,model=key,forecast=value,actual=None,offset=offset,n=len(pairs),effects=effects,bins=bins)

def summary(t,r):
    return dict(hour=t.isoformat(timespec='minutes'),target=(t+timedelta(hours=1)).isoformat(timespec='minutes'),
        model=r['model'],forecast=r['forecast'],actual=r['actual'],calibration_pairs=r['n'],adjustment=r['offset'],**r['x'])

with st.sidebar:
    st.title("◷  Fatigue Lab")
    st.caption("DORA STUDY   /   RESEARCH DEMO")
    page=st.radio("Workspace",["Social check-in","Automatic check-in","Forecast","History","Study results","Model guide","Researcher admin"])
    st.divider()
    st.metric("Forecast history",len(s.records))
    st.caption("One person per session. Download your history before refreshing or closing the tab. Clear entries before switching people.")
    if s.records and st.checkbox("Confirm clearing saved entries"):
        st.button("Clear history",on_click=reset)
st.markdown('<div class="eyebrow">WORKPLACE FATIGUE &nbsp; / &nbsp; NEXT-HOUR FORECASTING</div>',unsafe_allow_html=True)
if page!="Researcher admin": logout()
if page=="Researcher admin":
    admin()
elif page=="Automatic check-in":
    import auto_activity, importlib
    if not hasattr(auto_activity, "CLOUD"): importlib.reload(auto_activity)
    auto_activity.render()
elif page=="Social check-in":
    import social_checkin
    social_checkin.render()
elif page=="Forecast":
    st.title("Forecast the next check-in")
    st.caption("Live preview • Change an input to recalculate. The starting values are examples.")
    left,right=st.columns([1,1.1],gap="large")
    with left:
        key=st.selectbox("Prediction model",list(names),format_func=names.get)
        a,b=st.columns(2)
        day=a.date_input("Observation date",date.today())
        hour=b.selectbox("Current hour",range(8,18),index=6,format_func=lambda h:f"{h:02d}:00")
        t=datetime.combine(day,datetime.min.time()).replace(hour=hour)
        rating=st.slider("Current fatigue rating",1,100,35,help="1 means minimal fatigue and 100 means extreme fatigue.") if key in ['report','combined'] else None
        bins=None
        if key in ['behavior','combined']:
            st.subheader("Phone use")
            st.caption("Enter active seconds in each separate 10-minute interval before this check-in.")
            bins=[st.slider(label,0,600,val) for label,val in zip(['30–20 minutes ago','20–10 minutes ago','Last 10 minutes'],[60,90,120])]
            st.caption(f"Total phone use: {sum(bins)/60:.1f} minutes in the last half hour.")
        r=evaluate(key,t,rating,bins)
        duplicate=t in s.records
        if duplicate: st.info("An entry already exists for this hour. Choose another hour to save a new forecast.")
        if st.button("Save forecast",type="primary",disabled=duplicate):
            s.records[t]=r
            st.rerun()
        st.caption("To calibrate later forecasts, add the observed next-hour rating in History. Save entries in chronological order.")
    with right:
        st.markdown(f"""<div class="hero">PREDICTED RATING &nbsp; · &nbsp; {hour+1:02d}:00
        <div class="big">{r['forecast']:.2f} <span style="font-size:1.15rem">/ 100</span></div>
        {names[key]} &nbsp; · &nbsp; {r['n']} prior calibration pairs</div>""",unsafe_allow_html=True)
        if not 1<=r['forecast']<=100: st.warning("This raw estimate falls outside the rating scale. Treat it as unreliable.")
        st.subheader("How the score adds up")
        st.caption("Signed contributions in rating points. Positive values raise the forecast. Missing history uses training medians.")
        st.dataframe(pd.DataFrame({'Term':list(r['effects']),'Points':[f'{v:+.3f}' for v in r['effects'].values()]}),hide_index=True,width='stretch')
        st.download_button("Download forecast report",json.dumps({'observation':str(t),'target':str(t+timedelta(hours=1)),**r},indent=2),'forecast.json','application/json')
    st.info("Research estimate of a future self-rating. It cannot diagnose fatigue or establish that smartphone use caused it.")
elif page=="History":
    st.title("Forecast history")
    if not s.records: st.info("Save a forecast first. Return here after the next check-in to record the actual rating.")
    else:
        ts=sorted(s.records)
        frame=pd.DataFrame([summary(t,s.records[t]) for t in ts])
        st.dataframe(frame[['target','model','forecast','actual','calibration_pairs']],hide_index=True,width='stretch')
        if len(ts)>1: st.line_chart(frame.set_index('target')[['forecast','actual']].astype(float))
        t=st.selectbox("Select predicted check-in",ts,format_func=lambda t:str(t+timedelta(hours=1)))
        with st.form("outcome_"+t.isoformat()):
            actual=st.number_input("Observed fatigue at that check-in",1,100,value=s.records[t]['actual'],step=1)
            if st.form_submit_button("Record actual rating"):
                if actual is None: st.error("Enter the observed rating first.")
                else:
                    s.records[t]['actual']=actual
                    st.rerun()
        st.caption("Updates affect future previews only. Saved predictions stay unchanged.")
        st.download_button("Download history CSV",csv(frame),"my_forecasts.csv","text/csv")
elif page=="Study results":
    st.title("Day 3 evaluation")
    st.caption("Dora et al. • 849 training pairs on days 1–2 • 380 evaluation pairs from 78 returning participants. Day 3 was explored previously.")
    scores=pd.read_csv(ROOT/'Final_Evaluation_Results/scores.csv').sort_values('MAE')
    best=scores.iloc[0]
    for col,k in zip(st.columns(3),['MAE','RMSE','R2']): col.metric("Rating + time · "+k,f"{best[k]:.3f}")
    st.subheader("Mean absolute error · lower is better")
    st.bar_chart(scores.set_index('model')['MAE'],color='#128579')
    st.dataframe(scores.round(3),hide_index=True,width='stretch')
    st.download_button("Download scores CSV",csv(scores),"study_scores.csv","text/csv")
    st.info("Adding phone features to the rating model did not clearly improve forecasting. These study errors do not measure accuracy for new users.")
    for label,path in [('Day 3 prediction errors','Final_Evaluation_Results/day3.png'),('Day 2 feature contributions','Explainable_AI_Results/global.png'),('Ablation and sensitivity','Ablation_Results/effects.png')]:
        with st.expander(label): st.image(str(ROOT/path))
else:
    st.title("Model guide")
    st.markdown("""**Rating + time (report)** uses the current 1–100 self-rating and scheduled hour. Start here.

**Time only (clock)** needs just the hour. **Phone use + time (behavior)** uses phone activity instead of the current rating. **Rating + phone use + time (combined)** takes both.

**Example** — Choose 14:00 and a rating of 35. Save the forecast for 15:00. In History enter the rating actually observed at 15:00. Choose 15:00 for the next forecast. The model can now use the earlier completed pair.

**Calibration** uses compatible earlier entries from this session. New users start with zero adjustment. Phone history uses saved phone observations. A gap prevents the previous-hour feature from carrying forward. Feature contributions are model calculations, not causes.

**Scope** — The original study followed PhD candidates during working hours. This demo uses manually entered data and never monitors your device. It predicts general workplace fatigue, not social-network-specific exhaustion. No clinical risk categories have been validated.

[Original Dora et al. study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8261226/)""")
    st.dataframe(pd.read_csv(ROOT/'Model_Export/verification.csv'),hide_index=True)


