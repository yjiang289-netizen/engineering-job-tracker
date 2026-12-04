"""Read public job feeds; never submit applications. Python 3.11+, no dependencies."""
import csv, html, json, re, time
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote, urlparse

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

def get(url):
    req=Request(url,headers={'User-Agent':'EngineeringJobTracker/1.0','Accept':'application/json'})
    with urlopen(req,timeout=40) as r: return json.load(r)

def fetch(src):
    p=src['provider']; b=quote(src['board'],safe='')
    if p=='greenhouse':
        raw=get(f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs?content=true')['jobs']
        return [dict(id=str(j['id']),title=j['title'],location=j.get('location',{}).get('name',''),url=j.get('absolute_url',''),description=j.get('content',''),posted='',updated=j.get('updated_at',''),kind='',salary='') for j in raw]
    if p=='ashby':
        raw=get(f'https://api.ashbyhq.com/posting-api/job-board/{b}?includeCompensation=true')['jobs']
        return [dict(id=j.get('jobUrl',''),title=j['title'],location='; '.join([j.get('location','')]+[x.get('location','') for x in j.get('secondaryLocations',[])]),url=j.get('jobUrl',''),description=j.get('descriptionPlain') or j.get('descriptionHtml',''),posted=j.get('publishedAt',''),updated='',kind=j.get('employmentType',''),salary=(j.get('compensation') or {}).get('scrapeableCompensationSalarySummary','')) for j in raw if j.get('isListed',True)]
    if p=='lever':
        raw=get(f'https://api.lever.co/v0/postings/{b}?mode=json')
        return [dict(id=j['id'],title=j['text'],location=j.get('categories',{}).get('location',''),url=j.get('hostedUrl',''),description=' '.join([j.get('descriptionPlain') or j.get('description','')]+[x.get('text','')+' '+x.get('content','') for x in j.get('lists',[])]+[j.get('additionalPlain','')]),posted='',updated='',kind=j.get('categories',{}).get('commitment',''),salary=j.get('salaryDescriptionPlain','')) for j in raw]
    raise ValueError('Unknown provider')

def classify(j):
    title=j['title']; desc=plain(j['description']); loc=j['location']; low=desc.lower()
    if not (re.search(TITLE,title,re.I) and re.search(ROLE,title,re.I)) or re.search(SENIOR,title,re.I): return None
    if re.search(r'\b(?:software|firmware|frontend|backend|sales|account|recruiting|marketing)\b',title,re.I): return None
    us=bool(re.search(r'\b(?:United States|USA|U\.S\.|'+STATE_NAMES+r')\b',loc,re.I) or re.search(r'(?<![A-Za-z])(?:'+'|'.join(STATES)+r')(?![A-Za-z])',loc))
    if not us: return None
    ca=bool(re.search(r'\bCalifornia\b|(?<![A-Za-z])CA(?![A-Za-z])',loc))
    if re.search(NEG,desc,re.I) or ADDITIONAL_NEG.search(desc): return None
    evidence=re.search(POS,desc,re.I)
    visa='JD indicates sponsorship — verify' if evidence else ('Manual visa review' if re.search(REVIEW,desc,re.I) else 'Unknown')
    hard, review, low_exp=experience_rules(j['description'])
    if hard: return None
    exp=review+low_exp
    early=bool(re.search(r'\b(?:new grad\w*|entry.level|associate|early career|engineer i|intern\w*|co[- ]?op)\b',title,re.I) or low_exp)
    hits=[k for k in SKILLS if re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)',low)]
    score=min(100,40+min(30,len(hits)*4)+(15 if early else 0)+(10 if ca else 0)+(5 if evidence else 0)-(5 if review else 0))
    if score<65: return None
    typ='Intern / Co-op' if re.search(r'intern|co[- ]?op',title+' '+j['kind'],re.I) else 'Full-time / other — verify'
    if urlparse(j['url']).scheme!='https': return None
    return dict(title=title,location=loc,url=j['url'],score=score,visa=visa,visa_evidence=evidence.group(0) if evidence else '',experience='; '.join(dict.fromkeys(exp))[:240] or 'Not detected — verify',review='3+ years preferred or alternative — verify' if review else ('Early-career signals — verify' if early else 'Experience level unconfirmed'),kind=typ,skills=', '.join(hits),posted=j['posted'][:10],updated=j['updated'][:10],salary=plain(j['salary'])[:180],california=ca)

def main():
    now=datetime.now(timezone.utc).isoformat(timespec='seconds'); today=datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    path=ROOT/'data/history.json'; path.parent.mkdir(exist_ok=True)
    hist=json.loads(path.read_text()) if path.exists() else {}
    rows=[]; errors=[]; successful=[]
    for src in json.loads((ROOT/'sources.json').read_text()):
        company=src['company']; pending=[]
        try:
            for j in fetch(src):
                row=classify(j)
                if not row: continue
                key=company+'|'+j['id']; old=hist.get(key,{})
                row.update(company=company,key=key,first_seen=old.get('first_seen',today),last_seen=today,new=not old or old.get('first_seen')==today,stale=False)
                pending.append(row)
            successful.append(company)
            for row in pending: hist[row['key']]=row
            rows.extend(pending)
        except Exception as exc:
            errors.append(f'{company}: {type(exc).__name__}: {str(exc)[:150]}')
            rows.extend(dict(r,stale=True,new=False) for r in hist.values() if r['company']==company and r.get('active',True) and r.get('score',0)>=65 and not r.get('review','').startswith('3+ years mentioned'))
        time.sleep(.35)
    active={r['key'] for r in rows}
    for key,r in hist.items():
        if r['company'] in successful: r['active']=key in active
    cutoff=(datetime.fromisoformat(today).date()-timedelta(days=6)).isoformat()
    rows.sort(key=lambda r:(r['stale'],not (cutoff<=r.get('posted','')<=today),not r['new'],-r['score'],r['company'],r['title']))
    payload={'updated':now,'successful':successful,'errors':errors,'jobs':rows}
    (ROOT/'site').mkdir(exist_ok=True)
    (ROOT/'site/jobs.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2))
    path.write_text(json.dumps(hist,ensure_ascii=False,indent=2,sort_keys=True))
    fields=['company','title','location','kind','score','visa','visa_evidence','experience','review','skills','posted','updated','first_seen','last_seen','salary','url','stale']
    with (ROOT/'site/jobs.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader()
        # Prevent formulas from untrusted public feed text when opened in Excel.
        for r in rows: w.writerow({k:("'"+v if isinstance(v,str) and v[:1] in '=+-@\t\r' else v) for k,v in r.items() if k in fields})
    print(f'{len(rows)} candidates; {len(successful)} sources OK; {len(errors)} failed'); print('\n'.join(errors))
    if not successful: raise SystemExit('All sources failed; no deployment. Check Actions logs.')

if __name__=='__main__': main()

