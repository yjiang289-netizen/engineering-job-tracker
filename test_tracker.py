import unittest
from tracker import classify

def job(title='Process Engineer I', desc='Chemical engineering, CVD, Python. 0-2 years of experience.', location='Fremont, CA'):
    return dict(title=title,description=desc,location=location,url='https://example.com/job',posted='',updated='',kind='',salary='')

class TestFilters(unittest.TestCase):
    def test_match(self):
        r=classify(job()); self.assertTrue(r['california']); self.assertIn('cvd',r['skills']); self.assertEqual(r['visa'],'Unknown')
    def test_senior(self): self.assertIsNone(classify(job(title='Senior Process Engineer')))
    def test_no_sponsor(self): self.assertIsNone(classify(job(desc='We cannot provide visa sponsorship.')))
    def test_positive(self): self.assertTrue(classify(job(desc='Chemical engineering. Visa sponsorship is available.'))['visa'].startswith('JD indicates'))
    def test_non_us(self): self.assertIsNone(classify(job(location='Singapore')))
    def test_experience(self): self.assertIn('3+ years',classify(job(desc='Chemical engineering, CVD, Python. 3 years of experience.'))['review'])
