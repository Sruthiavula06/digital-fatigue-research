from pathlib import Path
import sqlite3,hashlib,json,csv
from datetime import datetime
from contextlib import closing
DB=Path(__file__).with_name('automatic_sessions.sqlite3')
FIELDS=['typing_gap_ms','scroll_px_s','post_gap_min','reply_s','emoji_per_hour','active_minutes','actions_per_hour']
COUNTS=['typing_pairs','scroll_pairs','posts','replies','emojis','likes','comments']
def unpack_counts(raw):
    if isinstance(raw,str):raw=json.loads(raw)
    return raw if raw is not None else [None]*len(COUNTS)
LEVELS=('Low','Medium','High')
def identifier(code):
    return hashlib.sha256(code.encode()).hexdigest()
def connect():
    c=sqlite3.connect(DB,timeout=10)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, uid TEXT, stamp TEXT, metrics TEXT);
    CREATE TABLE IF NOT EXISTS labels(session TEXT PRIMARY KEY, rating TEXT CHECK(rating IN ('Low','Medium','High')), answered TEXT);
    CREATE TABLE IF NOT EXISTS aliases(uid TEXT PRIMARY KEY, nickname TEXT);
    """)
    if 'event_counts' not in [x[1] for x in c.execute('PRAGMA table_info(sessions)')]:
        c.execute('ALTER TABLE sessions ADD COLUMN event_counts TEXT')
    if 'window_metrics' not in [x[1] for x in c.execute('PRAGMA table_info(sessions)')]:
        c.execute('ALTER TABLE sessions ADD COLUMN window_metrics TEXT')
    return c
def profile(code,event=None,delete=False):
    uid=identifier(code)
    with closing(connect()) as c,c:
        if delete:
            c.execute('DELETE FROM labels WHERE session IN (SELECT id FROM sessions WHERE uid=?)',(uid,))
            c.execute('DELETE FROM sessions WHERE uid=?',(uid,))
            c.execute('DELETE FROM aliases WHERE uid=?',(uid,))
        if event:
            sid,stamp,values,rating,nick,*extra=event
            if rating is not None and rating not in LEVELS: raise ValueError('Invalid label')
            if len(values)!=7: raise ValueError('Expected seven measurements')
            if c.execute('INSERT OR IGNORE INTO sessions (id,uid,stamp,metrics,event_counts,window_metrics) VALUES (?,?,?,?,?,?)',(sid,uid,stamp,json.dumps(values,allow_nan=False),json.dumps(extra[0]) if extra else None,json.dumps(extra[1],allow_nan=False) if len(extra)>1 and extra[1] is not None else None)).rowcount:
                if rating:
                    c.execute('INSERT INTO labels VALUES (?,?,?)',(sid,rating,datetime.now().astimezone().isoformat(timespec='seconds')))
                if nick:
                    c.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(uid,nick))
        nick=c.execute('SELECT nickname FROM aliases WHERE uid=?',(uid,)).fetchone()
        rows=c.execute('SELECT stamp,metrics,rating FROM sessions s LEFT JOIN labels l ON l.session=s.id WHERE uid=? ORDER BY s.stamp,s.rowid',(uid,))
        return (nick[0] if nick else ''),[(t,json.loads(v),r) for t,v,r in rows]
def export():
    dest=DB.parent/'Research_Exports'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    dest.mkdir(parents=True)
    with closing(connect()) as c:
        rows=c.execute('SELECT uid,stamp,metrics,rating,event_counts FROM sessions s JOIN labels l ON l.session=s.id ORDER BY uid,stamp,s.rowid').fetchall()
    data=[]
    for uid,t,v,r,raw in rows:
        values=json.loads(v)
        data.append(['P-'+uid[:16],t,*values,*unpack_counts(raw),r])
    complete=[row for row in data if None not in row[2:9]]
    for name,items in [('rated_sessions',data),('complete_sessions',complete)]:
        with (dest/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f)
            w.writerow(['participant_id','session_end',*FIELDS,*COUNTS,'self_reported_fatigue'])
            w.writerows(items)
    with (dest/'coverage.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['level','rated_sessions','participants','complete_sessions','complete_participants'])
        for label in (*LEVELS,'Overall'):
            x=[r for r in data if label=='Overall' or r[-1]==label]
            y=[r for r in x if None not in r]
            w.writerow([label,len(x),len(set(r[0] for r in x)),len(y),len(set(r[0] for r in y))])
    print('Rated:',len(data),' Complete:',len(complete),' Participants:',len(set(r[0] for r in data)))
    print('Private study export:',dest)
    return dest
if __name__=='__main__':export()

