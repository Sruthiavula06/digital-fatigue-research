from pathlib import Path
import hashlib, sqlite3, json, statistics, math, uuid
from datetime import datetime
import streamlit as st
import pandas as pd
from social_checkin import assess

base=Path(__file__).parent
DB=base/'automatic_sessions.sqlite3'
names=['Typing gap (ms)','Scroll (px/s)','Post interval (min)','Reply (s)','Emoji / active h','Active min','Actions / active h']
html="""<div id="lab">
<div id="status"></div><progress id="progress" max="300" aria-label="Active seconds toward five minutes"></progress><div id="coverage"></div><div id="stats"></div>
<div class="layout"><section><b>Community · simulated feed</b>
<div id="feed" tabindex="0"></div></section>
<section><b id="target">New post</b>
<textarea id="compose" placeholder="Share a thought or select Comment" maxlength="1000"></textarea>
<div id="emoji"></div><button class="main" id="publish">Publish</button><button id="new">Reset draft</button>
<hr><b>Practice messages</b><p id="question">Request a prompt to start the reply timer.</p>
<button id="prompt">Get message</button>
<textarea id="reply" disabled placeholder="Write your reply" maxlength="1000"></textarea>
<button id="respond">Send reply</button></section></div>
<button class="main" id="finish">Finish and rate</button><button id="cancel">Discard</button></div>"""
css="""
#lab{font:15px/1.4 system-ui;color:#163348;background:#eef5f4;padding:16px;border-radius:18px}
#status{font-weight:650;margin-bottom:10px}
#stats,.layout{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));margin-bottom:12px}
.layout{grid-template-columns:1fr 1fr}
section,#stats div{padding:12px;border-radius:12px;background:white;min-width:0}
#stats div{font-size:12px}strong{display:block;font-size:19px;color:#0c7168}
#feed{height:365px;overflow:auto;overflow-anchor:none;overscroll-behavior:contain}
article{border-bottom:1px solid #cee0de;padding:15px 4px;overflow-wrap:anywhere}
button{cursor:pointer;border:none;padding:9px;margin:3px;background:#def0ee;color:#11444a;border-radius:9px}
button:hover{background:#bfded9}button:disabled{opacity:.55}.main{background:#09645d;color:white}.main:hover{background:#13464a}
textarea{display:block;font:inherit;background:#f8fafa;color:#173342;border:1px solid #bfded9;border-radius:9px;padding:9px;box-sizing:border-box;width:100%;height:68px;margin:8px 0}
progress{width:100%;accent-color:#09645d}#coverage{margin:8px 0}button{min-height:46px;min-width:46px;font-size:16px}textarea{font-size:16px}
@media(max-width:650px){#lab{padding:8px}#finish,#cancel,#publish,#respond,#prompt{width:96%}.layout{grid-template-columns:1fr}#feed{height:230px}}
"""
@st.cache_resource
def component():
    return st.components.v2.component('dora_activity',html=html,css=css,js=(base/'activity.js').read_text(encoding='utf8'))

from session_store import profile,identifier,LEVELS
from research_backend import CLOUD
if CLOUD:
    from research_backend import profile
def render():
    s=st.session_state
    if not CLOUD:st.title('Digital fatigue study')
    st.caption('Practice feed • This page only • '+('Central study database' if CLOUD else 'Local session summaries'))
    if s.get('rating_pending'):
        stamp,values,counts=s.rating_pending
        st.subheader('How mentally fatigued do you feel right now?')
        st.caption('Choose your own rating after this session. There is no correct answer. The app has not selected a level for you.')
        st.text('Session ended · '+stamp)
        missing=[n for n,v in zip(names,values) if v is None]
        if missing: st.caption('Unavailable measurements will remain blank: '+', '.join(missing))
        rating=st.radio('Your current fatigue',LEVELS,index=None,horizontal=True,key='rating_'+s.session_token)
        st.caption('Low = little or no mental fatigue · Medium = noticeable mental fatigue · High = strong mental fatigue. This is an experimental single question.')
        save=st.button('Save my rating',type='primary',disabled=rating is None)
        skip=st.button('Skip rating and save measurements only')
        confirm=st.checkbox('I want to discard this session without saving',key='discard_'+s.session_token)
        discard=st.button('Discard entire session',disabled=not confirm)
        if save or skip or discard:
            if not discard:
                profile(s.active_code,(s.session_token,stamp,values,rating if save else None,s.session_nick,counts))
                s.save_notice="Rating and measurements saved." if save else "Measurements saved without a rating."
                s.saved_code=s.active_code
            s.active_code=''
            s.rating_pending=None
            s.session_nick=''
            st.rerun()
        st.caption('Choose an option before refreshing. Unsaved data disappears if you close this tab.')
        return
    if s.get('active_code'):
        st.info('Aim for five active minutes. Use the practice feed naturally. You may finish early or discard. The checklist shows available measurements. You do not need all seven.')
        st.caption('Two original posts give a post interval. Get message starts a timed reply. Hourly rates appear after five active minutes. Zero emojis or interactions are valid.')
        result=component()(key=s.session_token,on_finished_change=lambda:None)
        msg=getattr(result,'finished',None)
        if msg:
            if msg['save']:
                values=msg.get('values',[])
                counts=msg.get('counts',[])
                if len(counts)!=7 or any(type(x) is not int or not 0<=x<=10000000 for x in counts):
                    st.error('Invalid event counts. Please restart the session.')
                    return
                if len(values)!=7 or not all(x is None or (math.isfinite(x) and x>=0) for x in values): st.error('Invalid measurements');return
                if values[5] is None:
                    st.error('Missing duration.')
                    return
                for j,n in [(4,counts[4]),(6,counts[3]+counts[5]+counts[6])]:
                    values[j]=60*n/values[5] if values[5]>=5 else None
                s.rating_pending=(datetime.now().astimezone().isoformat(timespec='seconds'),values,counts)
                st.rerun()
            else: s.saved_code=''
            s.active_code=''
            st.rerun()
        if st.checkbox('Activity failed to load') and st.button('Exit without saving'):
            s.active_code=''
            st.rerun()
        return
    if s.get('save_notice'):st.success(s.pop('save_notice'))
    st.write('Allow about five active minutes. Only this simulated feed is measured. No text is saved. You can skip the fatigue question.')
    st.write('Use the same private participant code each visit. No account or browser extension needed.')
    if st.button('Generate a new participant code'):
        s.saved_code=''
        s.new_code='P-'+uuid.uuid4().hex
    if s.get('new_code'):
        st.caption('Copy and keep this private code. Paste it below. Each new participant needs a separate code.')
        st.code(s.new_code)
    with st.form('begin',clear_on_submit=True):
        code=st.text_input('Private participant code' if CLOUD else 'Participant code (at least 6 characters)',type='password',max_chars=80).strip()
        nick='' if CLOUD else st.text_input('Optional nickname for a new participant',max_chars=32,help='Use a pseudonym. Returning participants only need their code.')
        consent=st.checkbox('I consent to collection of seven activity summaries and counts of typing and scroll pairs, posts, replies, emojis, likes and comments, timestamps, a pseudonymous ID and my optional rating in the central research database for analysis and pooled export. I can discard the session.' if CLOUD else 'I agree to measure activity inside this practice feed and save the seven summary values and event counts, time, optional nickname and any rating I submit locally for research and pooled export (nickname excluded from export).')
        start=st.form_submit_button('Start session',type='primary')
        show=st.form_submit_button('View saved sessions')
    if start or show:
        s.new_code=''
        s.saved_code=''
        if CLOUD and not __import__('re').fullmatch('P-[a-f0-9]{32}',code):st.warning('Generate a code and paste it in full.')
        elif len(code)<6:st.warning('Use a code of at least six characters.')
        elif start and not consent:st.warning('Consent is needed to start measuring.')
        elif start:
            s.active_code=code
            s.session_nick=nick.strip()
            s.session_token=uuid.uuid4().hex
            st.rerun()
        else:s.saved_code=code
    with st.expander('Measurement and privacy'):
        st.write('Only activity inside the practice feed is measured. Message text is not saved. Anyone with your private code can view or delete your study history. Save the code securely. Deletion cannot recall prior exports.' if CLOUD else 'Only this simulated feed is measured. Drafts and posts remain in the browser and disappear on exit. No message content or individual key records are saved. The local database stores a hashed code, optional nickname, time, summaries and optional fatigue rating. Anyone with your code can view this history. Use an unrelated private code. This is a single-laptop demo.')
        st.write('Typing uses successive text input events under two seconds apart. Scroll speed uses consecutive feed scroll events under 250 ms apart. Post gap needs two original posts. Reply time runs from the simulated prompt until submission. Emoji counts include inserted symbols even if later deleted. Actions include likes, comments and replies. Time pauses in hidden tabs and after 60 seconds idle. New sessions under five active minutes omit hourly rates and are excluded from experimental comparisons.')
        st.write('Baseline = median of earlier sessions for each available signal. At least three prior readings per signal and four comparable signals are required. A 25% change in the directions listed in Social check-in counts as a flag. Medium starts at 2/7 flagged and High at 4/7. These are unvalidated demo rules.')
    if not s.get('saved_code'):return
    token=s.saved_code
    nickname,history=profile(token)
    if not history:st.info('No saved sessions for this code.');return
    stamp,latest,rating=history[-1]
    st.subheader('Latest session')
    pid='P-'+identifier(token)[:16]
    st.text((nickname+' · ' if nickname else '')+pid+'   |   '+stamp)
    st.metric('Self-reported fatigue',rating or 'Not rated')
    st.caption('Your own report is the study label. The rule-based comparison below is separate.')
    usual=[]
    for i in range(7):
        past=[v[i] for _,v,_ in history[:-1] if (v[5] or 0)>=5 and v[i] is not None]
        usual.append(statistics.median(past) if len(past)>=3 else None)
    pairs=[(u,v) if u and v is not None else (None,None) for u,v in zip(usual,latest)]
    level=assess(pairs) if (latest[5] or 0)>=5 else None
    if level:
        label,reasons,_=level
        st.subheader('Experimental fatigue level · '+label)
        st.caption('Rule-based comparison only. The Dora model was not trained on these seven signals. Changes do not establish fatigue or its cause.')
        for reason in reasons or ['No directional threshold was crossed.']:st.write('• '+reason.replace('likes, comments, shares and replies','likes, comments and replies'))
    elif (latest[5] or 0)<5:st.info('Short session. No experimental estimate.')
    else:st.info('Learning your baseline. Aim for five active minutes each time. Complete at least four sessions with comparable activities. Missing or zero baselines cannot be compared.')
    st.dataframe(pd.DataFrame({'Measurement':names,'Latest':latest,'Earlier median':usual}),hide_index=True)
    df=pd.DataFrame([[pid,t]+v+[r] for t,v,r in history],columns=['Participant ID','Session end']+names+['Self-reported fatigue'])
    st.write(f'{len(history)} saved session(s)')
    st.dataframe(df,hide_index=True)
    st.download_button('Download summaries',df.to_csv(index=False),'activity.csv')
    if st.button('Finish / switch participant'):s.saved_code='';st.rerun()
    if st.checkbox('Confirm deletion of all sessions for this code',key='delete_'+hashlib.sha256(token.encode()).hexdigest()) and st.button('Delete saved sessions'):
        profile(token,delete=True)
        s.saved_code=''
        st.rerun()


