from pathlib import Path
import os, re, time, json, secrets, hashlib, hmac
from contextlib import closing
import pandas as pd
import streamlit as st
from session_store import FIELDS, LEVELS, identifier, COUNTS, unpack_counts
ROOT=Path(__file__).parent
CLOUD=(ROOT/'cloud_mode.py').exists()
LOCAL_KEY=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'DoraStudy'/'researcher_key.txt'

def config():
    return st.secrets['study']

from contextlib import contextmanager

@contextmanager
def trust_bundle():
    import certifi, tempfile, ssl
    extra=ROOT/'supabase_ca.pem'
    if not extra.exists():
        yield certifi.where()
        return
    pem=extra.read_text(encoding='utf-8-sig').strip()
    if 'PRIVATE KEY' in pem or not pem.startswith('-----BEGIN CERTIFICATE-----'):
        raise ValueError('Invalid CA certificate')
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=pem)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'roots.pem'
        path.write_bytes(Path(certifi.where()).read_bytes()+b'\n'+pem.encode('ascii')+b'\n')
        yield str(path)

def db():
    import psycopg
    c=config()
    with trust_bundle() as roots:
        return psycopg.connect(host=c['host'].strip(),dbname='postgres',user='dora_app.'+c['project_ref'],
            port=5432,password=c['db_password'],sslmode='verify-full',sslrootcert=roots,
            connect_timeout=10,prepare_threshold=None)

def invite():
    s=st.session_state
    try:
        c=config()
        key=c['invite']
        if len(key)<16 or key.startswith('REPLACE'):raise ValueError()
        text=c['notice']
        if len(text)<=25 or 'REPLACE' in text:raise ValueError()
    except Exception:
        st.error('Study setup is incomplete. Contact the researcher.')
        st.stop()
    tag=hashlib.sha256(key.encode()).hexdigest()
    if s.get('admitted')!=tag:
        st.title('Digital fatigue study')
        st.caption(' · '.join(filter(None,[c.get('researcher_name',''),c.get('institution','')])))
        st.write('Use a simulated social feed for five active minutes. Participation is voluntary.')
        with st.expander('Study notice'):
            st.write(text)
    if not c.get('enrollment_open',False):
        st.info('Participant access is paused.')
        st.stop()
    if s.get('admitted')!=tag:
        with st.form('invite_form',clear_on_submit=True):
            entry=st.text_input('Study invite code',type='password',max_chars=150)
            if st.form_submit_button('Continue'):
                if hmac.compare_digest(entry.strip().encode(),key.encode()):
                    s.admitted=tag
                    st.rerun()
                st.error('Check the invite code.')
        st.stop()
    if st.sidebar.button('Leave study',help='Clear this screen and discard unsaved activity.'):
        for k in list(s.keys()):
            if k in ('admitted','new_code','saved_code','active_code','session_nick','session_token','rating_pending','pending_save','save_notice'): del s[k]
        st.rerun()

def profile(code,event=None,delete=False):
    if not re.fullmatch(r'P-[0-9a-f]{32}',code):
        st.error('Paste the full generated participant code.')
        st.stop()
    uid=identifier(code)
    try:
        with db() as conn:
            if delete:conn.execute('DELETE FROM dora.sessions WHERE uid=%s',(uid,))
            if event:
                sid,stamp,values,rating,_,counts,windows=event
                conn.execute('INSERT INTO dora.sessions (id,uid,stamp,metrics,rating,consent_version,event_counts,window_metrics) VALUES (%s,%s,%s,%s::jsonb,%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT (id) DO NOTHING',
                             (sid,uid,stamp,json.dumps(values,allow_nan=False),rating,config()['consent_version'],json.dumps(counts),json.dumps(windows,allow_nan=False) if windows else None))
            rows=conn.execute("SELECT stamp,metrics,rating FROM dora.sessions WHERE uid=%s ORDER BY stamp,id",(uid,)).fetchall()
        return '',[(t.isoformat(timespec='seconds'),v,r) for t,v,r in rows]
    except Exception:
        st.error('Database request could not be confirmed. Keep this tab open and retry. No local fallback is used.')
        st.stop()

def auth_call(path,token=None,credentials=None):
    import requests
    c=config()
    headers={'apikey':c['publishable_key']}
    if token:headers['Authorization']='Bearer '+token
    res=requests.request('POST' if credentials is not None else 'GET',
        'https://'+c['project_ref']+'.supabase.co/auth/v1/'+path,headers=headers,
        json=credentials,timeout=10,allow_redirects=False)
    res.raise_for_status()
    return res.json()

def logout():
    for k in ['admin_session','admin_since']:st.session_state.pop(k,None)

def allowed():
    s=st.session_state
    if time.time()-s.get('admin_since',0)>900:return False
    try:
        if CLOUD:
            u=auth_call('user',s.admin_session)
            return bool(u.get('email_confirmed_at')) and u['id']==config()['researcher_uid']
        return hmac.compare_digest(s.admin_session,hashlib.sha256(LOCAL_KEY.read_bytes().strip()).hexdigest())
    except Exception:return False

def records():
    if not allowed():raise PermissionError()
    if CLOUD:
        with db() as c:
            rows=c.execute('SELECT uid,stamp,metrics,rating,event_counts,window_metrics FROM dora.sessions ORDER BY stamp,id').fetchall()
    else:
        from session_store import connect
        with closing(connect()) as c:
            rows=[(u,t,json.loads(v),r,a,json.loads(w) if w else None) for u,t,v,r,a,w in c.execute('SELECT uid,stamp,metrics,rating,event_counts,window_metrics FROM sessions LEFT JOIN labels ON session=id ORDER BY stamp,sessions.rowid')]
    return pd.DataFrame([['P-'+u[:16],str(t),*v,r,*unpack_counts(a),*(w[0]+w[1] if w else [None]*14)] for u,t,v,r,a,w in rows],
        columns=['participant_id','session_end',*FIELDS,'self_reported_fatigue',*COUNTS,*EARLY,*LATE])

SIGNALS=['Typing gap (ms)','Scrolling speed (px/s)','Posting interval (min)','Reply latency (s)','Emojis per hour','Active time (min)','Interactions per hour']
DIRECTIONS=[1,-1,1,1,-1,1,-1]

EARLY=['first150_'+f for f in FIELDS]
LATE=['last150_'+f for f in FIELDS]

def estimates(df):
    out=df.copy()
    values=df[FIELDS].astype(float)
    valid=values.notna().all(axis=1) & values.active_minutes.ge(5)
    out['eligible']=valid
    ids=df.participant_id
    prior=valid.groupby(ids).cumsum().astype(int)-valid.astype(int)
    out['prior_complete']=prior
    base=values.where(valid,axis=0)
    if len(df):
        base=base.groupby(ids).transform(lambda x:x.shift().expanding(min_periods=1).median())
    cold=prior.eq(0)
    out['method']='Personalized'
    out.loc[prior.between(1,2),'method']='Adaptive'
    out.loc[cold,'method']='Within session'
    for f,a,b in zip(FIELDS,EARLY,LATE):
        base.loc[cold,f]=df.loc[cold,a].astype(float)
        values.loc[cold,f]=df.loc[cold,b].astype(float)
    delta=(values-base).div(base.where(base.gt(0)))*100
    delta.loc[cold,'active_minutes']=float('nan')
    flags=delta.mul(DIRECTIONS,axis=1).ge(25-1e-9)
    n=delta.notna().sum(axis=1)
    timed=delta[FIELDS[:4]].notna().sum(axis=1)
    out['comparable']=n
    out['status']='Estimated'
    out.loc[cold & ((n<4)|(timed<2)),'status']='Need four paired signals including two timing or scrolling measures with positive initial values.'
    out.loc[cold & df[EARLY+LATE].isna().all(axis=1),'status']='No window summaries saved. Earlier sessions cannot be split retrospectively.'
    out.loc[~cold & ~valid,'status']='All seven whole-session measurements are needed for a historical comparison.'
    rising=[f for f,d in zip(FIELDS,DIRECTIONS) if d>0]
    out.loc[~cold & valid & (base[rising].eq(0)&values[rising].gt(0)).any(axis=1),'status']='Percentage increase from zero is undefined.'
    out.loc[~df.five_min_target,'status']='At least five active minutes are needed.'
    ready=out.status.eq('Estimated')
    hits=flags.sum(axis=1)
    out['flag_count']=hits.where(ready).astype('Int64')
    out['experimental_level']=pd.Series(None,index=df.index,dtype=object)
    for mask,label in [(hits.lt(2),'Low'),(hits.between(2,3),'Medium'),(hits.ge(4),'High')]:
        out.loc[ready & mask,'experimental_level']=label
    return out,base,delta,flags

def participant_view(df,base,delta,flags):
    st.subheader('Digital fatigue by participant')
    if df.empty:
        st.info('No saved sessions yet.')
        return
    pid=st.selectbox('Select participant ID',sorted(df.participant_id.unique()),index=None)
    if not pid:return
    person=df.loc[df.participant_id==pid]
    i=st.selectbox('Session end · latest first',person.index[::-1].tolist(),
        format_func=lambda j:f'{df.at[j,"session_end"]} · session {person.index.get_loc(j)+1}',key='session_'+pid+'_'+str(len(person)))
    row=df.loc[i]
    st.caption(f'{pid} · {row.session_end} · {row.signals_available}/7 measurements · {row.prior_complete} earlier qualifying sessions')
    cold=row.method=='Within session'
    st.write('Method · '+row.method)
    if cold:
        st.caption('First and last 150 active seconds. Duration is a quality check. Middle time in longer sessions is excluded. An initial zero cannot support percentage change.')
    elif row.method=='Adaptive':
        st.caption('Preliminary comparison with the median of one or two earlier complete sessions.')
    if pd.notna(row.experimental_level):
        st.metric('Estimated digital fatigue',row.experimental_level)
        st.write(f'{row.flag_count} flags · {row.comparable} percentage changes available')
        for name,hit,change in zip(SIGNALS,flags.loc[i],delta.loc[i]):
            if hit:st.write(f'• {name} changed by {change:+.1f}%')
    else:
        st.info('Insufficient data. '+row.status)
    table=pd.DataFrame({'Signal':SIGNALS,
        ('First 150 s' if cold else 'Earlier median'):base.loc[i].values,
        ('Last 150 s' if cold else 'Selected session'):row[LATE if cold else FIELDS].to_numpy(dtype=float),
        'Change (%)':delta.loc[i].round(1).values})
    st.dataframe(table,hide_index=True)
    st.caption('Experimental rule. Longer typing gaps, posting intervals, replies and sessions or lower scrolling speed, emoji use and interaction frequency count as flags at 25% change. Low 0–1 · Medium 2–3 · High 4 or more. Within-session changes cannot establish fatigue at the start. The methods have different numbers of available signals.')
    labels=person.experimental_level.dropna()
    st.write(f'History · {len(labels)} estimated sessions out of {len(person)} saved')
    if len(labels):
        for col,label in zip(st.columns(3),LEVELS):
            col.metric(label+' share',f'{(labels==label).mean():.1%}')
    st.dataframe(person.iloc[::-1].drop(columns='self_reported_fatigue'),hide_index=True)

def admin():
    st.title('Researcher admin')
    st.caption('Supabase â€¢ Hosted study' if CLOUD else 'SQLite â€¢ This laptop only')
    s=st.session_state
    if not allowed():
        logout()
        if not CLOUD:st.info('Use your private local access key in '+str(LOCAL_KEY))
        with st.form('access',clear_on_submit=True):
            if CLOUD:email=st.text_input('Researcher email')
            pw=st.text_input('Password' if CLOUD else 'Local researcher key',type='password',max_chars=256)
            if st.form_submit_button('Sign in'):
                try:
                    if CLOUD:
                        s.admin_session=auth_call('token?grant_type=password',credentials={'email':email.strip(),'password':pw})['access_token']
                    else:s.admin_session=hashlib.sha256(pw.strip().encode()).hexdigest()
                    s.admin_since=time.time()
                    if allowed():st.rerun()
                except Exception:pass
                logout()
                st.error('Sign-in failed. Check credentials and setup.')
        return
    if st.button('Sign out'):
        logout()
        st.rerun()
    st.caption('Access is checked on each action for up to 15 minutes. Sign out and close the tab when finished.')
    st.button('Refresh data')
    try:df=records()
    except Exception as exc:
        msg=str(exc).lower()
        state=getattr(exc,'sqlstate',None)
        reason='Database connection or query failed'
        if isinstance(exc,PermissionError): reason='Researcher session verification failed. Sign out and back in'
        elif isinstance(exc,KeyError): reason='Required study setting missing'
        elif isinstance(exc,ImportError): reason='Database driver unavailable. Check requirements.txt'
        elif 'password authentication' in msg or state=='28P01': reason='Database password rejected for dora_app'
        elif 'tenant or user' in msg: reason='Pooler host, project reference or role mismatch'
        elif 'does not match' in msg or 'hostname mismatch' in msg: reason='TLS hostname mismatch. Verify the exact Session pooler host'
        elif 'expired' in msg: reason='Certificate or authorization expired'
        elif 'certificate' in msg or 'sslrootcert' in msg: reason='TLS certificate verification failed'
        elif 'translate host' in msg or 'resolve host' in msg or 'name resolution' in msg: reason='Pooler hostname lookup failed'
        elif 'timeout' in msg or 'timed out' in msg: reason='Database connection timed out'
        elif state=='42703': reason='Missing database column. Run Phase_9G.sql in Supabase'
        elif state=='42501': reason='Database permissions denied'
        elif state in ('42P01','3F000'): reason='Study table or schema missing'
        elif 'too many' in msg or 'maxclients' in msg: reason='Database connection limit reached'
        st.error('Unable to load study data. '+reason+'.')
        st.caption('Diagnostic: '+type(exc).__name__+' / '+str(state or 'no SQL state'))
        return
    df['five_min_target']=df.active_minutes.ge(5)
    df['signals_available']=df[FIELDS].notna().sum(axis=1)
    df,base,delta,flags=estimates(df)
    scored=df.dropna(subset=['experimental_level'])
    for col,label,n in zip(st.columns(4),['Participants','Sessions','Complete ≥5 min','Estimated'],[df.participant_id.nunique(),len(df),int(df.eligible.sum()),len(scored)]):
        col.metric(label,n)
    participant_view(df,base,delta,flags)
    st.subheader('Measurement coverage')
    quality=df[FIELDS].isna().sum().rename('Missing in saved sessions').to_frame()
    st.dataframe(quality)
    st.caption('Estimates are experimental. Keep exports private. Historical self-reports remain in a separate column. Never use estimated levels as independent training labels.')
    for label,table in [('all_sessions',df),('estimated_sessions',scored),('missing_features',quality.reset_index())]:
        st.download_button('Download '+label.replace('_',' '),table.to_csv(index=False).encode('utf-8-sig'),label+'.csv','text/csv')
