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
