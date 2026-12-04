"""Read public job feeds; never submit applications. Python 3.11+, no dependencies."""
import csv, html, json, re, time, sys, threading
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote, urlparse
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parent
TITLE=r'\b(?:process|equipment|product support|product|field service|field application|applications?|manufacturing|materials?|chemical|polymer|membrane|battery|electrochemical|quality|reliability|validation|metrology|yield|thin film|deposition|research|r&d|industrial|production|continuous improvement|failure analysis|water treatment|msat|process integration|installation|semiconductor|test|cell|electrochemistry|fabrication|characterization|analytical)\b'
ROLE=r'\b(?:engineer\w*|scientist\w*|research associate|intern\w*|co[- ]?op|graduate|rotational)\b'
SENIOR=r'\b(?:senior|sr\.?|staff|principal|manager|director|lead|head|supervisor|distinguished|engineer\s+(?:iii|iv|v|3|4|5))\b'
SKILLS=['chemical engineering','materials science','semiconductor','cvd','thin film','cleanroom','process optimization','troubleshooting','calibration','qualification','polymer','membrane','sem','afm','xrd','saxs','ftir','icp-oes','hplc','lc-ms','electrochemical','python','matlab','spc','yield','root cause','data analysis']
STATES='AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split()
STATE_NAMES='Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming'
NEG=r'(?:\b(?:no|without)\s+(?:employment\s+|work\s+|visa\s+|immigration\s+)*sponsorship\b|\b(?:unable to|cannot|can not|will not|does not|do not|not able to)\s+(?:provide\s+|offer\s+|support\s+)?(?:visa\s+|immigration\s+|employment\s+)?sponsor\w*|sponsorship\s+(?:is\s+)?(?:not available|not offered|not provided)|\b(?:us|u\.s\.|united states)\s+citizenship\s+(?:is\s+)?required|must be (?:a )?(?:us|u\.s\.|united states) citizen|must (?:be|hold) (?:a )?(?:lawful )?permanent residen\w*)'
POS=r'\b(?:visa|immigration|h-?1b)\s+sponsorship\s+(?:is\s+)?(?:available|provided|offered)|\b(?:we|company)\s+(?:will|can)\s+sponsor\b'
REVIEW=r'\b(?:sponsor\w*|citizenship|security clearance|export control\w*|itar|work authorization|authorized to work|ph\.?d\.?)\b'
EXP=r'\b(?:\d+\s*[-–]\s*)?\d+\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:relevant\s+|professional\s+|industry\s+|hands-on\s+|direct\s+|work\s+|engineering\s+)*experience\b'

# Preserve bullet/paragraph boundaries for qualification context.
EXP2 = re.compile(r"(?<![\w.-])(?:at least\s+|minimum(?: of)?\s+|more than\s+)?(?P<lo>\d{1,2}|three|four|five|six|seven|eight|nine|ten|two|one|zero)\s*(?:\+|(?:[-–—]|to)\s*\d{1,2})?\s*(?:years?|yrs?)\b(?:\s+of)?", re.I)
PREFERRED = re.compile(r"\b(?:preferred|desirable|nice to have|a plus|bonus|advantage)\b", re.I)
ALTERNATIVE = re.compile(r"\b(?:or|with)\s+(?:an?\s+)?(?:advanced degree|master(?:'s|’s)?|m\.?s\.?\b|ph\.?d\.?|equivalent (?:education|experience|combination))|\b(?:master(?:'s|’s)?|advanced degree)\b.{0,45}\b(?:substitut|in lieu|instead|years?)", re.I)
ADDITIONAL_NEG = re.compile(r"\b(?:not eligible for (?:visa |employment )?sponsorship|sponsorship (?:will not|cannot) be (?:provided|offered)|(?:visa |immigration |employment )?sponsorship (?:is )?(?:not supported|unavailable)|without (?:the )?(?:need|requirement) for (?:future |current |visa |employment )*sponsorship|without (?:current or future |future |visa |employment )*sponsorship|(?:u\.s\.|us|united states) citizens only|(?:only|must be) (?:a )?(?:u\.s\.|us|united states) citizen|(?:must (?:be|have)|requires?) (?:a )?(?:green card|permanent residen\w*))\b", re.I)

def qualification_lines(raw):
    raw=html.unescape(str(raw or ''))
    raw=re.sub(r'<(?:br\s*/?|/?(?:li|p|div|h[1-6]|ul|ol|tr))\b[^>]*>', '\n', raw, flags=re.I)
    raw=re.sub(r'<[^>]+>', ' ',raw)
    return [re.sub(r'\s+',' ',x).strip() for x in re.split(r'[\n\r]+|(?<=[.!?])\s+(?=[A-Z])|[•●]',raw) if x.strip()]

def experience_rules(raw):
    hard=[]; review=[]; low=[]; preferred_section=False
    numbers=dict(zero=0,one=1,two=2,three=3,four=4,five=5,six=6,seven=7,eight=8,nine=9,ten=10)
    for line in qualification_lines(raw):
        if re.match(r'^(?:preferred|desired|nice to have|bonus|additional preferred)\b.{0,45}:?$',line,re.I) and not EXP2.search(line): preferred_section=True
        elif re.match(r'^(?:minimum|required|basic|essential|what you bring|qualifications|requirements)\b.{0,45}:?$',line,re.I) and not EXP2.search(line): preferred_section=False
        for m in EXP2.finditer(line):
            # Exclude date/tenure facts not clearly related to qualifications.
            if not re.search(r'\b(?:experience|background|working|work|professional|industry|engineering|manufacturing|research|developing|hands.on)\b',line,re.I): continue
            value=m.group('lo').lower(); n=int(value) if value.isdigit() else numbers[value]
            snippet=line[max(0,m.start()-30):min(len(line),m.end()+110)]
            if n<3: low.append(snippet); continue
            if preferred_section or PREFERRED.search(line) or ALTERNATIVE.search(line) or re.search(r'\b(?:required|minimum|at least)\b',line,re.I) and re.search(r'\bor\b.{0,30}\b(?:degree|education)\b',line,re.I): review.append(snippet)
            else: hard.append(snippet)
    return hard,review,low

def plain(s):
    s=html.unescape(str(s or '')); s=re.sub(r'<[^>]+>', ' ',s)
    return re.sub(r'\s+',' ',html.unescape(s)).strip()

# Workday requests are serialized across all companies. No proxy or access bypass.
WD_LOCK=threading.Lock()
WD_LAST=0.0
WD_STOP=''
WD_STARTED=None
WD_INTERVAL=1.0
WD_BUDGET_SECONDS=25*60
WD_MAX_WAIT=90

class WorkdayDeferred(Exception):
    pass

def retry_delay(value, now=None):
    if not value: return 60.0
    try: return max(1.0, float(value))
    except (ValueError, TypeError):
        try:
            d=parsedate_to_datetime(value)
            return max(1.0,(d-(now or datetime.now(timezone.utc))).total_seconds())
        except (ValueError, TypeError, OverflowError): return 60.0

def _get_once(url,payload=None):
    req=Request(url,data=json.dumps(payload).encode() if payload is not None else None,headers={'User-Agent':'EngineeringJobTracker/3.1','Accept':'application/json','Content-Type':'application/json'})
    with urlopen(req,timeout=20) as r: return json.load(r)

def get(url, payload=None):
    global WD_LAST, WD_STOP, WD_STARTED
    if not (urlparse(url).hostname or '').endswith('.myworkdayjobs.com'):
        return _get_once(url,payload)
    with WD_LOCK:
        if WD_STARTED is None: WD_STARTED=time.monotonic()
        for attempt in range(2):
            if WD_STOP: raise WorkdayDeferred(WD_STOP)
            if time.monotonic()-WD_STARTED>=WD_BUDGET_SECONDS:
                WD_STOP='Workday daily request time budget reached; deferred'; raise WorkdayDeferred(WD_STOP)
            time.sleep(max(0, WD_INTERVAL-(time.monotonic()-WD_LAST)))
            try: return _get_once(url,payload)
            except HTTPError as exc:
                if exc.code!=429: raise
                delay=retry_delay(exc.headers.get('Retry-After') if exc.headers else None)
                if attempt or delay>WD_MAX_WAIT or time.monotonic()-WD_STARTED+delay>=WD_BUDGET_SECONDS:
                    WD_STOP='Workday 429: further requests deferred for this run (server rate limit)'; raise WorkdayDeferred(WD_STOP) from exc
                print(f'Workday 429: honoring Retry-After / backoff of {delay:.0f}s',flush=True)
                time.sleep(delay)
            finally: WD_LAST=time.monotonic()

def fetch(src):
    if src['provider']=='workday': return fetch_workday(src)
    p=src['provider']; b=quote(src['board'],safe='')
    if p=='greenhouse':
        raw=get(f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs?content=true')['jobs']
        return [dict(id=str(j['id']),title=j['title'],location=j.get('location',{}).get('name',''),url=j.get('absolute_url',''),description=j.get('content',''),posted=j.get('first_published','') or '',updated=j.get('updated_at',''),kind='',salary='') for j in raw]
    if p=='ashby':
        raw=get(f'https://api.ashbyhq.com/posting-api/job-board/{b}?includeCompensation=true')['jobs']
        return [dict(id=j.get('jobUrl',''),title=j['title'],location='; '.join([j.get('location','')]+[x.get('location','') for x in j.get('secondaryLocations',[])]),url=j.get('jobUrl',''),description=j.get('descriptionHtml') or j.get('descriptionPlain',''),posted=j.get('publishedAt',''),updated='',kind=j.get('employmentType',''),salary=(j.get('compensation') or {}).get('scrapeableCompensationSalarySummary','')) for j in raw if j.get('isListed',True)]
    if p=='lever':
        raw=get(f'https://api.lever.co/v0/postings/{b}?mode=json')
        return [dict(id=j['id'],title=j['text'],location=j.get('categories',{}).get('location',''),url=j.get('hostedUrl',''),description=' '.join([j.get('descriptionPlain') or j.get('description','')]+[x.get('text','')+' '+x.get('content','') for x in j.get('lists',[])]+[j.get('additionalPlain','')]),posted='',updated='',kind=j.get('categories',{}).get('commitment',''),salary=j.get('salaryDescriptionPlain','') or format_lever_salary(j.get('salaryRange'))) for j in raw]
    raise ValueError('Unknown provider')

def classify(j):
    title=j['title']; desc=plain(j['description']); loc=j['location'] or ''; low=desc.lower()
    if not (re.search(TITLE,title,re.I) and re.search(ROLE,title,re.I)) or re.search(SENIOR,title,re.I): return None
    if re.search(r'\b(?:software|firmware|frontend|backend|sales|account|recruiting|marketing)\b',title,re.I): return None
    us=bool(re.search(r'\b(?:United States|USA|'+STATE_NAMES+r')\b',loc,re.I) or re.search(r'(?<![A-Za-z])US(?![A-Za-z])',loc) or re.search(r'(?<![A-Za-z])(?:'+'|'.join(STATES)+r')(?![A-Za-z])',loc))
    if not us: return None
    ca=bool(re.search(r'\bCalifornia\b|(?<![A-Za-z])CA(?![A-Za-z])',loc))
    if re.search(NEG,desc,re.I) or ADDITIONAL_NEG.search(desc): return None
    evidence=re.search(POS,desc,re.I)
    if re.search(r'\b(?:ph\.?d\.?|doctorate)\s+(?:is\s+)?required\b|\bmust (?:have|hold) (?:a )?(?:ph\.?d\.?|doctorate)\b',desc,re.I): return None
    visa='JD indicates sponsorship — verify' if evidence else ('Manual visa review' if re.search(REVIEW,desc,re.I) else 'Unknown')
    hard, review, low_exp=experience_rules(j['description'])
    if hard: return None
    exp=review+low_exp
    early=bool(re.search(r'\b(?:new grad\w*|entry.level|associate|early career|engineer i|intern\w*|co[- ]?op)\b',title,re.I) or low_exp)
    hits=[k for k in SKILLS if re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)',low)]
    score=min(100,40+min(30,len(hits)*4)+(15 if early else 0)+(10 if ca else 0)+(5 if evidence else 0)-(5 if review else 0))
    if score<65: return None
    typ=job_type(title,j.get('kind','')); grad=graduation_check(title,j['description'],typ)
    if grad[0]=='conflict': return None
    deadline=deadline_text(j)
    if deadline and re.fullmatch(r'\d{4}-\d{2}-\d{2}',deadline) and deadline<datetime.now(ZoneInfo('America/New_York')).date().isoformat(): return None
    if urlparse(j['url']).scheme!='https': return None
    return dict(title=title,location=loc,url=j['url'],score=score,visa=visa,visa_evidence=evidence.group(0) if evidence else '',experience='; '.join(dict.fromkeys(exp))[:240] or 'Not detected — verify',review='3+ years preferred or alternative — verify' if review else ('Early-career signals — verify' if early else 'Experience level unconfirmed'),kind=typ,skills=', '.join(hits),posted=(j.get('posted') or '')[:10],updated=(j.get('updated') or '')[:10],salary=salary_text(j),deadline=deadline,graduation=grad[1],graduation_status=grad[0],posted_at=exact_timestamp(j.get('posted','')),posted_relative=j.get('posted_relative',''),california=ca)


# Workday uses a public read-only career-search POST, not application submission.
# Safety bounds: stop on partial scans and preserve old records for that source.
MAX_LIST=240
MAX_DETAILS=20
class PartialFeed(Exception):
    pass

def title_candidate(title):
    return bool(re.search(TITLE,title,re.I) and re.search(ROLE,title,re.I) and not re.search(SENIOR,title,re.I) and not re.search(r'\b(?:software|firmware|frontend|backend|sales|account|recruiting|marketing)\b',title,re.I))

def fetch_workday(src):
    host=src['host']; tenant=host.split('.')[0]; board=src['board']
    if not re.fullmatch(r'[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com',host): raise ValueError('Invalid Workday host')
    base=f'https://{host}/wday/cxs/{tenant}/{quote(board,safe="")}'
    public=f'https://{host}/{quote(board,safe="")}'
    candidates=[]; offset=0; total=None; partial=False; seen=set()
    while offset<MAX_LIST:
        try:
            data=get(base+'/jobs',{'appliedFacets':{},'limit':20,'offset':offset,'searchText':''})
        except Exception:
            if not offset: raise
            partial=True; break
        batch=data['jobPostings']; total=int(data['total'])
        if total<offset+len(batch): partial=True; total=max(total,offset+len(batch))
        if not batch:
            if offset<total: partial=True
            break
        for x in batch:
            path=x.get('externalPath','')
            if not path.startswith('/job/') or path in seen: continue
            seen.add(path)
            if title_candidate(x.get('title','')): candidates.append(x)
        offset+=len(batch)
        if offset>=total: break
        time.sleep(.15)
    if total is None: raise ValueError('No Workday result')
    if offset<total or len(candidates)>MAX_DETAILS: partial=True
    # Prefer US and California listing locations, then preserve the board order.
    candidates.sort(key=lambda x: (not bool(re.search(r'\b(?:US|USA|United States|California|CA)\b',x.get('locationsText',''))),not bool(re.search(r'\b(?:California|CA)\b',x.get('locationsText','')))))
    result=[]; failures=0
    for x in candidates[:MAX_DETAILS]:
        path=x['externalPath']
        try:
            j=get(base+path)['jobPostingInfo']; desc=j.get('jobDescription','')
            if not desc: raise ValueError('Missing job description')
            loc='; '.join(dict.fromkeys(str(y) for y in [j.get('location',''),*j.get('additionalLocations',[]),x.get('locationsText','')] if y))
            result.append(dict(id=str(j.get('jobReqId') or path),title=j.get('title') or x['title'],location=loc,url=j.get('externalUrl') or public+path,description=desc,posted=j.get('startDate','') or '',updated='',kind=j.get('timeType','') or '',salary='',deadline=j.get('endDate','') or '',posted_relative=x.get('postedOn','')))
        except Exception as exc:
            partial=True; failures+=1
            if failures<=2: print(f"{src['company']} detail: {type(exc).__name__}: {str(exc)[:100]}")
            if isinstance(exc,WorkdayDeferred) or failures>=3: break
        time.sleep(.12)
    if candidates and not result and failures: raise PartialFeed('All attempted details failed')
    return result,partial,f'list {offset}/{total}; detail {len(result)}/{len(candidates)}; errors {failures}'

def job_type(title,kind):
    kind=kind or ''; text=title+' '+kind
    if re.search(r'\bco[-\s]?op\b|cooperative education',text,re.I): return 'Co-op'
    if re.search(r'\bintern(?:ship)?\b',text,re.I): return 'Internship'
    if re.search(r'\b(?:part[- ]?time|contract(?:or)?|temporary)\b',kind,re.I): return 'Other / verify'
    return 'Full-time' if re.search(r'full[- ]?time|regular|permanent',kind,re.I) else 'Full-time / verify'

MONTHS={m:i for i,m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(),1)}
MONTH=r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'

def graduation_check(title,raw,kind):
    # Only reject explicit graduation windows or required latest graduation.
    target=(2027,12 if kind in ('Internship','Co-op') else 5)
    notes=[]; found=False
    for line in qualification_lines(raw):
        if not re.search(r'graduat|degree completion|complet(?:e|ed|ion).*degree',line,re.I): continue
        m=re.search(r'(?:between|from)\s+('+MONTH+r')\s+(20\d\d)\s+(?:and|to|through|[-–])\s+('+MONTH+r')\s+(20\d\d)',line,re.I)
        if m:
            a,b,c,d=m.groups(); lo=(int(b),MONTHS[a.lower()[:3]]); hi=(int(d),MONTHS[c.lower()[:3]])
            if re.search(PREFERRED,line): notes.append(line[:180]);continue
            if lo<=hi:
                if not lo<=target<=hi:return 'conflict',line[:180]
                found=True; notes.append(line[:180]);continue
        m=re.search(r'(?:graduat\w*|degree completion).{0,35}?\b(?:by|no later than|on or before)\s+('+MONTH+r')\s+(20\d\d)',line,re.I)
        if m and not PREFERRED.search(line):
            a,b=m.groups(); end=(int(b),MONTHS[a.lower()[:3]])
            if target>end:return 'conflict',line[:180]
            found=True;notes.append(line[:180]);continue
        m=re.search(r'(?:graduat\w*|degree completion).{0,35}?\b(?:no earlier than|on or after|not before)\s+('+MONTH+r')\s+(20\d\d)',line,re.I)
        if m and not PREFERRED.search(line):
            a,b=m.groups(); start=(int(b),MONTHS[a.lower()[:3]])
            if target<start:return 'conflict',line[:180]
            found=True;notes.append(line[:180]);continue
        if re.search(r'20\d\d|return to school|returning to|enrolled|graduat',line,re.I):notes.append(line[:180])
    # Season titles are useful signals, not a promise of eligibility.
    season=re.search(r'\b(?:spring|summer|fall|winter)\s+20\d\d\b',title,re.I)
    if season:notes.insert(0,season.group(0))
    label=f'目标毕业 {target[0]}-{target[1]:02d}；'+('明确日期范围符合（仍需核实）' if found else '未确认毕业条件')
    return ('match' if found else 'review'),label+('；'+' | '.join(notes)[:350] if notes else '')

def exact_timestamp(x):
    if not isinstance(x,str) or 'T' not in x:return ''
    try:
        d=datetime.fromisoformat(x.replace('Z','+00:00'))
        return d.astimezone(timezone.utc).isoformat() if d.tzinfo else ''
    except ValueError:return ''

def format_lever_salary(s):
    if not isinstance(s,dict):return ''
    lo,hi=s.get('min'),s.get('max'); currency=s.get('currency',''); interval=s.get('interval','')
    return f'{currency} {lo} – {hi} / {interval}' if isinstance(lo,(int,float)) and isinstance(hi,(int,float)) else ''

def salary_text(j):
    if j.get('salary'):return plain(j['salary'])[:300]
    money=r'\$\s*\d[\d,]*(?:\.\d{1,2})?\s*(?:[kK])?'
    lines=qualification_lines(j.get('description'))
    for i,line in enumerate(lines):
        if re.search(r'salary|pay range|compensation|hourly rate|base pay|pay scale',line,re.I) or (i and re.fullmatch(r'(?:salary|pay range|compensation|hourly rate|base pay|pay scale)\s*:?',lines[i-1],re.I)):
            m=re.search(money+r'\s*(?:–|—|-|to)\s*'+money+r'(?:\s*(?:per (?:hour|year)|/hr|/year|annually|hourly))?',line,re.I)
            if m:return m.group(0)
    return ''

def deadline_text(j):
    raw=j.get('deadline','')
    if isinstance(raw,str) and re.match(r'^\d{4}-\d{2}-\d{2}',raw):return raw[:10]
    for line in qualification_lines(j.get('description')):
        m=re.search(r'(?:application deadline|apply by|applications close|application closing date|end date)\s*[: ]\s*('+MONTH+r'\s+\d{1,2},?\s+20\d\d|20\d\d-\d\d-\d\d)',line,re.I)
        if m:
            t=m.group(1)
            if re.fullmatch(r'\d{4}-\d\d-\d\d',t):return t
            n=re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2}),?\s+(20\d\d)',t)
            if n:
                a,b,c=n.groups()
                try:return datetime(int(c),MONTHS[a.lower()[:3]],int(b)).date().isoformat()
                except ValueError:pass
    return ''

DOL_URL='https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/LCA_Disclosure_Data_FY2025_Q4.xlsx'
DOL_PAGE='https://www.dol.gov/agencies/eta/foreign-labor/performance'

def employer_norm(s):
    # Strip punctuation and common legal suffixes only. No fuzzy company matches.
    s=re.sub(r'[^A-Z0-9 ]',' ',str(s).upper()); s=' '.join(s.split())
    return re.sub(r'\s+(?:INCORPORATED|INC|CORPORATION|CORP|LLC|L L C|LTD|LIMITED|LP|L P|CO|COMPANY)$','',s)

def count_lca(rows,sources):
    header=next(rows); idx={str(x).strip().upper():i for i,x in enumerate(header)}
    required=['EMPLOYER_NAME','VISA_CLASS','CASE_STATUS','CASE_NUMBER']
    if not all(x in idx for x in required):raise ValueError('Missing DOL columns')
    aliases={}
    for src in sources:
        for a in [src['company'],*src.get('aliases',[])]:aliases.setdefault(employer_norm(a),set()).add(src['company'])
    counts={};seen=set();n=0
    for row in rows:
        n+=1
        if len(row)<=max(idx[x] for x in required):continue
        if str(row[idx['VISA_CLASS']]).strip().upper()!='H-1B' or str(row[idx['CASE_STATUS']]).strip().upper()!='CERTIFIED':continue
        employer=str(row[idx['EMPLOYER_NAME']]); case=str(row[idx['CASE_NUMBER']]); match=aliases.get(employer_norm(employer),set())
        if len(match)!=1 or not case or case=='None' or case in seen:continue
        seen.add(case);c=next(iter(match));item=counts.setdefault(c,{'count':0,'names':[]});item['count']+=1
        if employer not in item['names']:item['names'].append(employer)
    return counts,n

def refresh_lca():
    import tempfile, shutil
    from openpyxl import load_workbook
    sources=json.loads((ROOT/'sources.json').read_text()); dest=ROOT/'data/lca_summary.json'
    with tempfile.TemporaryDirectory() as t:
        file=Path(t)/'lca.xlsx'
        req=Request(DOL_URL,headers={'User-Agent':'EngineeringJobTracker/3.0'})
        with urlopen(req,timeout=60) as r,file.open('wb') as f:
            shutil.copyfileobj(r,f)
        w=load_workbook(file,read_only=True,data_only=True)
        try:counts,n=count_lca(w.active.values,sources)
        finally:w.close()
    if n<1000:raise ValueError('Unexpectedly small disclosure dataset')
    dest.parent.mkdir(exist_ok=True); dest.write_text(json.dumps({'period':'FY2025 Q4 cumulative','source':DOL_URL,'counts':counts,'rows_checked':n},ensure_ascii=False,indent=2))
    print(f'DOL rows checked: {n}; matched employers: {len(counts)}')

def history_evidence(company,lca):
    item=lca.get('counts',{}).get(company)
    if item:return dict(lca_count=item['count'],lca_names=', '.join(item['names']),lca_period=lca['period'],lca_source=lca['source'],lca_status='历史认证 LCA 记录（非本岗位担保）')
    return dict(lca_count=None,lca_names='',lca_period=lca.get('period',''),lca_source=lca.get('source',DOL_PAGE),lca_status='未匹配到记录（不代表不担保）' if lca else 'DOL 数据未读取')

def read_source(src):
    result=fetch(src)
    jobs,partial,note=result if isinstance(result,tuple) else (result,False,f'{len(result)} listings')
    if not isinstance(jobs,list):raise ValueError('Unexpected feed schema')
    return jobs,partial,note

def process_company(company,boards,history,today,now,lca):
    result=[]; partial=False; reports=[]; ok=0; observed=set()
    for src in boards:
        if src['provider']=='manual':continue
        try:
            jobs,limited,note=read_source(src)
            errors=0
            for j in jobs:
                try:
                    key=company+'|'+j['id']
                    row=classify(j)
                    observed.add(key)
                except (KeyError,TypeError,ValueError,AttributeError):
                    errors+=1;continue
                if not row:continue
                old=history.get(key,{})
                row.update(company=company,key=key,first_seen=old.get('first_seen',today),first_seen_at=old.get('first_seen_at','') if old else now,last_seen=today,new=not old or old.get('first_seen')==today,stale=False,active=True,**history_evidence(company,lca));result.append(row)
            limited=limited or bool(errors);partial|=limited;ok+=1
            reports.append(dict(company=company,provider=src['provider'],board=src['board'],status='partial' if limited else 'ok',detail=note+(f'; {errors} malformed records' if errors else '')))
        except Exception as exc:
            partial=True;reports.append(dict(company=company,provider=src['provider'],board=src['board'],status='error',detail=f'{type(exc).__name__}: {str(exc)[:160]}'))
    unique={r['key']:r for r in result}
    if partial or not ok:
        for key,r in history.items():
            if r.get('company')==company and r.get('active',True) and r.get('score',0)>=65 and key not in observed and key not in unique and not r.get('review','').startswith('3+ years mentioned'):
                old=dict(r,stale=True,new=False)
                old.update(history_evidence(company,lca));old.setdefault('first_seen_at','');old.setdefault('graduation','未重新核查');old.setdefault('deadline','');old.setdefault('posted_at','');old.setdefault('posted_relative','');old['kind']=job_type(old['title'],old.get('kind',''));unique[key]=old
    return list(unique.values()),ok>0 and not partial,ok,reports,observed

def main():
    now=datetime.now(timezone.utc).isoformat(timespec='seconds');today=datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    path=ROOT/'data/history.json';path.parent.mkdir(exist_ok=True)
    hist=json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(hist,dict):raise ValueError('History must be an object; refusing overwrite')
    sources=json.loads((ROOT/'sources.json').read_text()); lp=ROOT/'data/lca_summary.json'
    lca=json.loads(lp.read_text()) if lp.exists() else {}
    groups={};manual=[]
    for src in sources:
        if src['provider']=='manual':manual.append(src);continue
        groups.setdefault(src['company'],[]).append(src)
    rows=[];reports=[];complete=set();any_ok=set();observed=set()
    priority=['Applied Materials','KLA','ASML','Micron','Intel','Agilent','Entegris','NVIDIA','GlobalFoundries','Analog Devices','DuPont','Dow','Genentech']
    order=sorted(groups,key=lambda c:(any(x['provider']=='workday' for x in groups[c]),priority.index(c) if c in priority else len(priority)))
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(process_company,c,groups[c],hist,today,now,lca):c for c in order}
        for f in as_completed(futures):
            c=futures[f];r,full,ok,report,seen=f.result();rows.extend(r);reports.extend(report);observed.update(seen)
            if full:complete.add(c)
            if ok:any_ok.add(c)
            print(c, 'OK' if full else 'PARTIAL' if ok else 'FAILED',flush=True)
    if not any_ok:raise SystemExit('All sources failed; existing history and deployment retained.')
    active={r['key'] for r in rows}
    for key,r in hist.items():
        if r.get('company') in complete or key in observed:r['active']=key in active
    for r in rows:
        if not r.get('stale'):hist[r['key']]=r
    cutoff=(datetime.now(timezone.utc)-timedelta(hours=24)).isoformat()
    rows.sort(key=lambda r:(r['stale'],not bool(r.get('first_seen_at') and r['first_seen_at']>=cutoff),not bool(r.get('posted_at') and r['posted_at']>=cutoff),-r['score'],r['company'],r['title']))
    config_map={(x['company'],x.get('board')):x.get('verification','') for x in sources}
    for r in reports:r['configuration']=config_map.get((r['company'],r['board']),'')
    reports.sort(key=lambda x:(x['company'],x['board']))
    payload={'version':'3.1','updated':now,'successful':sorted(complete),'partial':sorted(any_ok-complete),'errors':[r['company']+': '+r['detail'] for r in reports if r['status']=='error'],'source_reports':reports,'configured_companies':len(groups),'manual':manual,'lca_period':lca.get('period',''),'lca_rows_checked':lca.get('rows_checked',0),'jobs':rows}
    (ROOT/'site').mkdir(exist_ok=True)
    (ROOT/'site/jobs.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2))
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(hist,ensure_ascii=False,indent=2,sort_keys=True));tmp.replace(path)
    fields=['key','company','title','location','kind','score','visa','visa_evidence','lca_status','lca_count','lca_names','lca_period','graduation','experience','review','skills','posted','posted_at','posted_relative','updated','first_seen','first_seen_at','last_seen','salary','deadline','url','stale']
    with (ROOT/'site/jobs.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rows:w.writerow({k:("'"+v if isinstance(v,str) and v[:1] in '=+-@\t\r' else v) for k,v in r.items() if k in fields})
    print(f'{len(rows)} candidates; {len(complete)} complete; {len(any_ok-complete)} partial; {len(groups)-len(any_ok)} failed')

if __name__=='__main__':
    if '--refresh-lca' in sys.argv:refresh_lca()
    else:main()

