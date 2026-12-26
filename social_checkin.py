from datetime import datetime
import json
import streamlit as st
# Direction indicates the illustrative change counted by this demonstration.
fields=[
("Typing rhythm","ms between keys",200,280,1),
("Scrolling speed","pixels / second",400,250,-1),
("Posting interval","minutes between posts",30,30,1),
("Reply latency","seconds to reply",60,120,1),
("Emoji usage","emojis / active hour",8,8,-1),
("Session duration","minutes",40,65,1),
("Social interactions","likes, comments, shares and replies / active hour",20,12,-1)]
def assess(values):
    reasons=[]; rows=[]
    for (name,unit,_,__,direction),(base,now) in zip(fields,values):
        if base is None or now is None: continue
        if base<=0 or now<0: raise ValueError('Usual values must be positive and current values cannot be negative.')
        delta=(now-base)/base*100
        hit=direction*delta>=25-1e-9
        if hit: reasons.append(f"{name} {'increased' if delta>0 else 'decreased'} by {abs(delta):.1f}% ({base:g} → {now:g} {unit}).")
        rows.append(dict(feature=name,unit=unit,usual=base,current=now,change_percent=round(delta,2),flagged=hit))
    if len(rows)<4: return None
    ratio=len(reasons)/len(rows)
    level='High' if ratio>=4/7 else 'Medium' if ratio>=2/7 else 'Low'
    return level,reasons,rows

def render():
    st.title('Social media check-in')
    st.caption('Illustrative fatigue levels • Manual inputs • No device monitoring')
    st.info('This rule-based demo compares your activity with your usual behavior. It has not been validated against fatigue ratings. The trained forecast is separate.')
    sample=st.toggle('Use sample data',value=True)
    mode='example' if sample else 'manual'
    if sample: st.caption('Showing a fictional example. Turn off sample data to enter your own observations.')
    a,b,c=st.columns([1.3,1,1])
    uid=a.text_input('Name or user ID',value='Demo-01' if sample else '',key=mode+'user',max_chars=50).strip()
    day=b.date_input('Check-in date',key=mode+'day')
    hour=c.time_input('Check-in time',value=st.session_state.setdefault("checkin_start",datetime.now().time().replace(second=0,microsecond=0)),step=60,key=mode+'hour')
    with st.expander('How the levels work'):
        st.write('A signal counts when it changes at least 25% in the selected direction. Longer key gaps, posting intervals, reply times and sessions count, as do lower scrolling speed, emoji rate and interaction rate. These are assumptions for demonstration. Changes may have other explanations.')
        st.write('With seven valid comparisons, 0–1 flags gives Low, 2–3 Medium, and 4–7 High. With four to six comparisons the same fractions apply (Medium ≥ 2/7 and High ≥ 4/7). Missing comparisons are excluded. The count is not a probability.')
    left,right=st.columns([1.2,1],gap='large')
    with left:
        st.subheader('Compare activity')
        st.caption('Use a comparable session for your usual values. Leave unknown values blank, including intervals with no events. Use zero only for a measured zero.')
        inputs=[]
        for i,(name,unit,base,now,_) in enumerate(fields):
            a,b,c=st.columns([1.55,1,1])
            a.write('**'+name+'**')
            a.caption(unit)
            u=b.number_input('Usual',min_value=0.01,value=float(base) if sample else None,key=f'{mode}u{i}',step=1.0)
            v=c.number_input('Current',min_value=0.0,value=float(now) if sample else None,key=f'{mode}v{i}',step=1.0)
            inputs.append((u,v))
    with right:
        st.subheader('Check-in result')
        if not uid:
            st.warning('Enter a name or user ID.')
            return
        stamp=f'{day} {hour:%H:%M}'
        st.text(uid+'  •  '+stamp)
        result=assess(inputs)
        if result is None:
            st.info('Enter at least four complete pairs to see a level.')
            return
        level,reasons,rows=result
        color={'Low':'#146453','Medium':'#8a500b','High':'#92344a'}[level]
        st.markdown(f'<div class="hero" style="background:{color}">FATIGUE LEVEL · RULE-BASED DEMO<div class="big">{level}</div>{len(reasons)} of {len(rows)} comparisons flagged</div>',unsafe_allow_html=True)
        st.subheader('Why this level?')
        st.write(f'{len(reasons)} of {len(rows)} signals crossed the demonstration threshold. These changes explain the label, not the cause of fatigue.')
        for reason in reasons: st.write('• '+reason)
        if not reasons: st.write('No measured change reached 25% in a flagged direction.')
        if len(rows)<7: st.caption(f'{7-len(rows)} unavailable comparisons excluded.')
        report=dict(user=uid,check_in=stamp,sample=sample,method='Unvalidated directional change rule, 25% threshold',level=level,reasons=reasons,measurements=rows)
        st.download_button('Download check-in report',json.dumps(report,indent=2,ensure_ascii=False),'social_checkin.json','application/json')
        st.caption('The user ID labels this report only. It does not load a profile or use the Forecast history. Clear personal fields before sharing the screen.')

