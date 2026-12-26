from pathlib import Path
import os, re, time, json, secrets, hashlib, hmac
from contextlib import closing
import pandas as pd
import streamlit as st
from session_store import FIELDS, LEVELS, identifier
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
    st.write(text)
    if not c.get('enrollment_open',False):
        st.info('Participant access is paused.')
        st.stop()
    tag=hashlib.sha256(key.encode()).hexdigest()
    if s.get('admitted')!=tag:
        with st.form('invite_form',clear_on_submit=True):
            entry=st.text_input('Study invite code',type='password',max_chars=150)
            if st.form_submit_button('Continue'):
                if hmac.compare_digest(entry.strip().encode(),key.encode()):
                    s.admitted=tag
                    st.rerun()
                st.error('Check the invite code.')
        st.stop()
    if st.button('Leave study and clear this screen'):
        for k in list(s.keys()):
            if k in ('admitted','new_code','saved_code','active_code','session_nick','session_token','rating_pending'): del s[k]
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
                sid,stamp,values,rating,_=event
                conn.execute('INSERT INTO dora.sessions (id,uid,stamp,metrics,rating,consent_version) VALUES (%s,%s,%s,%s::jsonb,%s,%s) ON CONFLICT (id) DO NOTHING',
                             (sid,uid,stamp,json.dumps(values,allow_nan=False),rating,config()['consent_version']))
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
            rows=c.execute('SELECT uid,stamp,metrics,rating FROM dora.sessions ORDER BY stamp').fetchall()
    else:
        from session_store import connect
        with closing(connect()) as c:
            rows=[(u,t,json.loads(v),r) for u,t,v,r in c.execute('SELECT uid,stamp,metrics,rating FROM sessions LEFT JOIN labels ON session=id ORDER BY stamp')]
    return pd.DataFrame([['P-'+u[:16],str(t),*v,r] for u,t,v,r in rows],
        columns=['participant_id','session_end',*FIELDS,'self_reported_fatigue'])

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
        elif state=='42501': reason='Database permissions denied'
        elif state in ('42P01','3F000'): reason='Study table or schema missing'
        elif 'too many' in msg or 'maxclients' in msg: reason='Database connection limit reached'
        st.error('Unable to load study data. '+reason+'.')
        st.caption('Diagnostic: '+type(exc).__name__+' / '+str(state or 'no SQL state'))
        return
    rated=df[df.self_reported_fatigue.isin(LEVELS)]
    complete=rated.dropna(subset=FIELDS)
    for col,label,n in zip(st.columns(4),['Participants','Sessions','Rated','Rated + complete'],[df.participant_id.nunique(),len(df),len(rated),len(complete)]):
        col.metric(label,n)
    st.caption('Unrated sessions: '+str(len(df)-len(rated))+' Â· Rated sessions missing features: '+str(len(rated)-len(complete)))
    def counts(x):return x.self_reported_fatigue.value_counts().reindex(LEVELS,fill_value=0)
    coverage=pd.DataFrame({'Rated sessions':counts(rated),'Complete sessions':counts(complete),'People':rated.groupby('self_reported_fatigue').participant_id.nunique().reindex(LEVELS,fill_value=0)})
    st.subheader('Self-reported fatigue')
    st.bar_chart(coverage['Rated sessions'],color='#10796c')
    st.dataframe(coverage)
    quality=rated[FIELDS].isna().sum().rename('Missing in rated sessions').to_frame()
    st.subheader('Measurement coverage')
    st.dataframe(quality)
    st.caption('Only self-rated rows are exported for training. No participant access codes or names. Keep exports private.')
    for label,table in [('rated_sessions',rated),('complete_sessions',complete),('coverage',coverage.reset_index()),('missing_features',quality.reset_index())]:
        st.download_button('Download '+label.replace('_',' '),table.to_csv(index=False).encode('utf-8-sig'),label+'.csv','text/csv')

