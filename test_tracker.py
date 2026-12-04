import unittest
from tracker import classify, experience_rules

def job(title='Process Engineer I', desc='Chemical engineering, CVD, Python. 0-2 years of experience.', location='Fremont, CA'):
    return dict(title=title,description=desc,location=location,url='https://example.com/job',posted='',updated='',kind='',salary='')

class TestFilters(unittest.TestCase):
    def test_match(self):
        r=classify(job()); self.assertTrue(r['california']); self.assertIn('cvd',r['skills']); self.assertEqual(r['visa'],'Unknown')
    def test_senior(self): self.assertIsNone(classify(job(title='Senior Process Engineer')))
    def test_no_sponsor(self): self.assertIsNone(classify(job(desc='We cannot provide visa sponsorship.')))
    def test_positive(self): self.assertTrue(classify(job(desc='Chemical engineering, CVD, Python. Visa sponsorship is available.'))['visa'].startswith('JD indicates'))
    def test_non_us(self): self.assertIsNone(classify(job(location='Singapore')))
    def test_experience(self):
        for phrase in ['3 years of experience','10+years of experience','3 – 7 years of experience','Minimum 5 years of semiconductor process engineering background','three years of experience']:
            with self.subTest(phrase=phrase): self.assertIsNone(classify(job(desc='Chemical engineering, CVD, Python. '+phrase)))
    def test_preferred(self): self.assertIsNotNone(classify(job(desc='Chemical engineering, CVD, Python, SEM. 3 years of experience preferred.')))
    def test_preferred_section(self): self.assertFalse(experience_rules('<h3>Preferred qualifications</h3><li>5 years of experience</li>')[0])
    def test_degree_alternative(self): self.assertIsNotNone(classify(job(desc='Chemical engineering, CVD, Python, SEM. 3 years of experience or a master’s degree.')))
    def test_minimum_score(self): self.assertIsNone(classify(job(title='Process Engineer',desc='Other experience',location='Boise, ID')))
    def test_citizen(self): self.assertIsNone(classify(job(desc='Chemical engineering, Python, CVD. Must be a US citizen.')))
    def test_future_sponsor(self): self.assertIsNone(classify(job(desc='Chemical engineering, Python, CVD. Must work without current or future sponsorship.')))
    def test_low_exp(self): self.assertIsNotNone(classify(job(desc='Minimum 2 years of direct process or manufacturing engineering background. Chemical engineering, CVD, Python.')))

from unittest.mock import patch
from tracker import (job_type, graduation_check, salary_text, deadline_text, exact_timestamp,
                     count_lca, history_evidence, fetch_workday, process_company)

class TestV3(unittest.TestCase):
    def test_types(self):
        self.assertEqual(job_type('Process Engineering Co-op','Internship'),'Co-op')
        self.assertEqual(job_type('Battery Test Intern','Full time'),'Internship')
        self.assertEqual(job_type('Process Engineer','Full time'),'Full-time')
        self.assertEqual(job_type('Process Engineer','Contract'),'Other / verify')
    def test_grad_windows(self):
        for kind,expected in [('Internship','match'),('Co-op','match'),('Full-time','conflict')]:
            self.assertEqual(graduation_check('', 'Must graduate between August 2027 and May 2028.',kind)[0],expected)
    def test_grad_latest(self):
        self.assertEqual(graduation_check('', 'Graduate by June 2027.', 'Full-time')[0],'match')
        self.assertEqual(graduation_check('', 'Graduate by June 2027.', 'Internship')[0],'conflict')
        self.assertEqual(graduation_check('', 'Graduate by June 2027 preferred.', 'Internship')[0],'review')
    def test_grad_unknown(self):
        self.assertEqual(graduation_check('Summer 2027 Intern','Currently enrolled.', 'Internship')[0],'review')
    def test_salary(self):
        self.assertEqual(salary_text({'description':'<p>Salary:</p><p>$124,000.00 - $171,000.00</p>'}),'$124,000.00 - $171,000.00')
        self.assertEqual(salary_text({'description':'No stated pay.'}),'')
    def test_deadline(self):
        self.assertEqual(deadline_text({'description':'Application deadline: December 7, 2027'}),'2027-12-07')
        self.assertEqual(deadline_text({'deadline':'2027-12-07T00:00:00','description':''}),'2027-12-07')
    def test_timestamp(self):
        self.assertEqual(exact_timestamp('2026-12-04'),'')
        self.assertEqual(exact_timestamp('2026-12-04T12:00:00Z'),'2026-12-04T12:00:00+00:00')
    def test_lca(self):
        rows=iter([('EMPLOYER_NAME','VISA_CLASS','CASE_STATUS','CASE_NUMBER'),('Applied Materials Inc.','H-1B','Certified','a'),('Applied Materials Inc.','H-1B','Certified','a'),('Applied Materials Inc.','E-3','Certified','b'),('Applied Materials Inc.','H-1B','Denied','c'),('Other Applied Materials','H-1B','Certified','d')]); result,n=count_lca(rows,[{'company':'Applied Materials'}]);self.assertEqual(n,5);self.assertEqual(result['Applied Materials']['count'],1)
        self.assertIsNone(history_evidence('Other',{})['lca_count'])
    def test_workday_adapter(self):
        src={'company':'Test','host':'example.wd1.myworkdayjobs.com','board':'External','provider':'workday'}
        listing={'total':1,'jobPostings':[{'title':'Process Engineer I','externalPath':'/job/California/Process_R123','locationsText':'Santa Clara, CA','postedOn':'Posted Today'}]}
        detail={'jobPostingInfo':{'jobReqId':'R123','title':'Process Engineer I','jobDescription':'Chemical engineering, CVD, Python. 0-2 years of experience.','location':'Santa Clara, CA','timeType':'Full time','startDate':'2026-12-04'}}
        with patch('tracker.get',side_effect=[listing,detail]) as f:
            rows,partial,note=fetch_workday(src)
            self.assertEqual(f.call_args_list[0].args[1]['offset'],0)
        self.assertFalse(partial);self.assertEqual(rows[0]['id'],'R123');self.assertEqual(classify(rows[0])['kind'],'Full-time')
    def test_history_retained(self):
        src={'company':'Test','provider':'greenhouse','board':'test'};j=job();j['id']='123';old=classify(j);old.update(company='Test',key='Test|123',first_seen='2026-11-01',active=True)
        with patch('tracker.read_source',return_value=([j],False,'1 listing')):
            rows,full,ok,reports,observed=process_company('Test',[src],{'Test|123':old},'2026-12-04','2026-12-04T12:00:00+00:00',{})
        self.assertEqual(rows[0]['first_seen'],'2026-11-01');self.assertEqual(rows[0]['first_seen_at'],'');self.assertTrue(full)
    def test_partial_keeps_old(self):
        src={'company':'Test','provider':'workday','board':'test'};j=job();old=classify(j);old.update(company='Test',key='Test|123',first_seen='2026-11-01',active=True)
        with patch('tracker.read_source',return_value=([],True,'cap reached')):
            rows,full,ok,reports,observed=process_company('Test',[src],{'Test|123':old},'2026-12-04','2026-12-04T12:00:00+00:00',{})
        self.assertTrue(rows[0]['stale']);self.assertFalse(full)
    def test_filtered_not_restored(self):
        src={'company':'Test','provider':'workday','board':'test'};j=job();old=classify(j);old.update(company='Test',key='Test|123',first_seen='2026-11-01',active=True);j['id']='123';j['description']='We cannot provide visa sponsorship.'
        with patch('tracker.read_source',return_value=([j],True,'cap reached')):
            rows,full,ok,reports,observed=process_company('Test',[src],{'Test|123':old},'2026-12-04','2026-12-04T12:00:00+00:00',{})
        self.assertFalse(rows);self.assertIn('Test|123',observed)

    def test_pipeline_history_and_output(self):
        import json, tempfile
        from pathlib import Path
        from tracker import main
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'data').mkdir();(p/'site').mkdir()
            src={'company':'Test','provider':'greenhouse','board':'test'}
            (p/'sources.json').write_text(json.dumps([src]))
            j=job();j['id']='123';old=classify(j);old.update(company='Test',key='Test|123',first_seen='2026-11-01',active=True)
            closed=dict(old,key='Test|456',first_seen='2026-10-01')
            (p/'data/history.json').write_text(json.dumps({'Test|123':old,'Test|456':closed}))
            with patch('tracker.ROOT',p),patch('tracker.read_source',return_value=([j],False,'1 listing')):main()
            hist=json.loads((p/'data/history.json').read_text());data=json.loads((p/'site/jobs.json').read_text())
            self.assertEqual(hist['Test|123']['first_seen'],'2026-11-01');self.assertFalse(hist['Test|456']['active']);self.assertEqual(data['successful'],['Test']);self.assertEqual(len(data['jobs']),1);self.assertTrue((p/'site/jobs.csv').exists())


class TestV31(unittest.TestCase):
    def test_retry_delay(self):
        from tracker import retry_delay
        from datetime import datetime, timezone
        self.assertEqual(retry_delay('120'),120)
        self.assertEqual(retry_delay(None),60)
        self.assertEqual(retry_delay('Fri, 04 Dec 2026 12:01:00 GMT',datetime(2026,12,4,12,0,tzinfo=timezone.utc)),60)
    def test_429_retry_then_success(self):
        from tracker import get
        from urllib.error import HTTPError
        url='https://example.wd1.myworkdayjobs.com/test'
        with patch('tracker.WD_STARTED',None),patch('tracker.WD_STOP',''),patch('tracker.WD_LAST',0),patch('tracker.time.sleep') as sleep,patch('tracker._get_once',side_effect=[HTTPError(url,429,'Too Many Requests',{'Retry-After':'5'},None),{'ok':True}]) as req:
            self.assertEqual(get(url),{'ok':True});self.assertEqual(req.call_count,2);sleep.assert_any_call(5.0)
    def test_long_retry_after_defers_workday(self):
        from tracker import get, WorkdayDeferred
        from urllib.error import HTTPError
        url='https://example.wd1.myworkdayjobs.com/test'
        with patch('tracker.WD_STARTED',None),patch('tracker.WD_STOP',''),patch('tracker.WD_LAST',0),patch('tracker.time.sleep'),patch('tracker._get_once',side_effect=HTTPError(url,429,'Too Many Requests',{'Retry-After':'3600'},None)) as req:
            with self.assertRaises(WorkdayDeferred):get(url)
            with self.assertRaises(WorkdayDeferred):get(url)
            self.assertEqual(req.call_count,1)
    def test_lca_summary_shape(self):
        from tracker import history_evidence
        data={'period':'FY2025 Q4 cumulative','source':'https://www.dol.gov/','counts':{'Example':{'count':3,'names':['Example Inc.']}},'rows_checked':1000}
        self.assertEqual(history_evidence('Example',data)['lca_count'],3)
        self.assertIsNone(history_evidence('Other',data)['lca_count'])

