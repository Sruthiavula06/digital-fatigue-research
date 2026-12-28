from pathlib import Path
import hashlib, sqlite3, json, statistics, math, uuid
from datetime import datetime
import streamlit as st
import pandas as pd


base=Path(__file__).parent
DB=base/'automatic_sessions.sqlite3'
names=['Typing gap (ms)','Scroll (px/s)','Post interval (min)','Reply (s)','Emoji / active h','Active min','Actions / active h']
html="""<div id="lab">
<div id="status"></div><progress id="progress" max="300" aria-label="Active seconds toward five minutes"></progress>
<div class="layout"><section><b>Practice feed</b>
<div id="feed" tabindex="0"></div></section>
<section><b id="target">New post</b>
<textarea id="compose" placeholder="Share a thought or select Comment" maxlength="1000"></textarea>
<div id="emoji"></div><button class="main" id="publish">Publish</button><button id="new">Clear draft</button>
<hr><b>Practice messages</b><p id="question"></p>
<button id="prompt">Get message</button>
<textarea id="reply" disabled placeholder="Write your reply" maxlength="1000"></textarea>
<button id="respond">Send reply</button></section></div>
<button class="main" id="finish">Finish and save</button><button id="cancel">Discard</button></div>"""
css="""
#lab{font:15px/1.4 system-ui;color:#163348;background:#eef5f4;padding:16px;border-radius:18px}
#status{font-weight:650;margin-bottom:10px}
.layout{display:grid;gap:10px;grid-template-columns:1fr 1fr;margin:12px 0}
section{padding:12px;border-radius:12px;background:white;min-width:0}
#question:empty{display:none}
#feed{height:365px;overflow:auto;overflow-anchor:none;overscroll-behavior:contain}
article{border-bottom:1px solid #cee0de;padding:15px 4px;overflow-wrap:anywhere}
button{cursor:pointer;border:none;padding:9px;margin:3px;background:#def0ee;color:#11444a;border-radius:9px}
button:hover{background:#bfded9}button:disabled{opacity:.55}.main{background:#09645d;color:white}.main:hover{background:#13464a}
textarea{display:block;font:inherit;background:#f8fafa;color:#173342;border:1px solid #bfded9;border-radius:9px;padding:9px;box-sizing:border-box;width:100%;height:68px;margin:8px 0}
progress{width:100%;accent-color:#09645d}button{min-height:46px;min-width:46px;font-size:16px}textarea{font-size:16px}
@media(max-width:650px){#lab{padding:8px}#finish,#cancel,#publish,#respond,#prompt{width:96%}.layout{grid-template-columns:1fr}#feed{height:230px}}
"""
@st.cache_resource
def component():
    return st.components.v2.component('dora_activity',html=html,css=css,js=(base/'activity.js').read_text(encoding='utf8'))

from session_store import profile,identifier
from research_backend import CLOUD
if CLOUD:
    from research_backend import profile
def render():
    s=st.session_state
    if s.get('pending_save'):
        stamp,values,counts,*parts=s.pending_save
        st.info('Saving activity. If saving fails, keep this tab open and retry.')
        st.button('Retry save',key='retry_'+s.session_token)
        profile(s.active_code,(s.session_token,stamp,values,None,s.session_nick,counts,parts[0] if parts else None))
        s.pending_save=None
        s.active_code=''
        s.saved_code=''
        s.session_nick=''
        s.save_notice='Activity saved. Thank you for participating.'
        st.rerun()
    if s.get('active_code'):
        st.caption('Scroll, post and reply naturally throughout the five minutes. Avoid personal details.')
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
                windows=msg.get('windows') if values[5]>=5 else None
                if windows is not None and not (
                    isinstance(windows,list) and len(windows)==2 and all(
                    isinstance(w,list) and len(w)==7 and w[5]==2.5 and all(
                    x is None or (type(x) in (int,float) and math.isfinite(x) and 0<=x<=1e12)
                    for x in w) for w in windows)):
                    st.error('Invalid window measurements.')
                    return
                s.pending_save=(datetime.now().astimezone().isoformat(timespec='seconds'),values,counts,windows)
                st.rerun()
            else: s.saved_code=''
            s.active_code=''
            st.rerun()
        return
    if s.get('save_notice'):
        st.success(s.save_notice)
        if st.button('Done',type='primary'):
            s.pop('save_notice',None)
            s.pop('admitted',None)
            st.rerun()
        return
    st.subheader('Join the study')
    st.caption('Use your private code each visit. New here? Generate one below.')
    if st.button('Generate a new participant code'):
        s.saved_code=''
        s.new_code='P-'+uuid.uuid4().hex
    if s.get('new_code'):
        st.caption('Save this code privately and paste it below.')
        st.code(s.new_code)
    st.write('Five active minutes · Only this practice feed is measured. No message text is saved.')
    with st.expander('Study details and privacy'):
        if CLOUD:st.write(st.secrets['study']['notice'])
        st.write('We save your study ID, time, and summaries of typing, scrolling, posts, replies, emojis, interactions and active time. This includes counts and summaries for the first and last 150 active seconds.')
        st.write('Researchers use these summaries for experimental fatigue estimates and pooled exports. '+('Data is stored in the central study database.' if CLOUD else 'Data is stored locally. Existing nicknames are excluded from exports.'))
        st.write('Participation is voluntary. You may discard before saving. Anyone with your code can view or delete your sessions. Deletion cannot recall earlier exports.')
    with st.form('begin',clear_on_submit=True):
        code=st.text_input('Private participant code' if CLOUD else 'Participant code (at least 6 characters)',type='password',max_chars=80).strip()
        nick=''
        consent=st.checkbox('I agree to share my activity summaries for fatigue research as described above.')
        start=st.form_submit_button('Start session',type='primary')
        show=st.form_submit_button('View saved sessions')
    if start or show:
        s.saved_code=''
        if CLOUD and not __import__('re').fullmatch('P-[a-f0-9]{32}',code):st.warning('Generate a code and paste it in full.')
        elif len(code)<6:st.warning('Use a code of at least six characters.')
        elif start and not consent:st.warning('Consent is needed to start measuring.')
        elif start:
            s.new_code=''
            s.active_code=code
            s.session_nick=nick.strip()
            s.session_token=uuid.uuid4().hex
            st.rerun()
        else:s.saved_code=code
    if not s.get('saved_code'):return
    token=s.saved_code
    nickname,history=profile(token)
    if not history:st.info('No saved sessions for this code.');return
    pid='P-'+identifier(token)[:16]
    st.text((nickname+' · ' if nickname else '')+pid)
    df=pd.DataFrame([[pid,t]+v for t,v,_ in history],columns=['Participant ID','Session end']+names)
    st.write(f'{len(history)} saved session(s)')
    st.dataframe(df[['Session end','Active min']],hide_index=True)
    st.download_button('Download summaries',df.to_csv(index=False),'activity.csv')
    if st.button('Finish / switch participant'):s.saved_code='';st.rerun()
    if st.checkbox('Confirm deletion of all sessions for this code',key='delete_'+hashlib.sha256(token.encode()).hexdigest()) and st.button('Delete saved sessions'):
        profile(token,delete=True)
        s.saved_code=''
        st.rerun()


