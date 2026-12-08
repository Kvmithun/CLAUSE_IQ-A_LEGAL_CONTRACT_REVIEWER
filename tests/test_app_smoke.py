import os
import unittest
# The smoke suite exercises routes without starting the optional database worker.
os.environ['MONGODB_URI']=''
from fastapi.testclient import TestClient
from app import app

class AppSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client=TestClient(app,follow_redirects=False)
    @classmethod
    def tearDownClass(cls):
        cls.client.close()
    def test_public_home_loads(self):
        response=self.client.get('/')
        self.assertEqual(response.status_code,200)
        self.assertIn('Understand every clause.',response.text)
    def test_auth_page_loads(self):
        response=self.client.get('/login')
        self.assertEqual(response.status_code,200)
        self.assertIn('Create account',response.text)
    def test_workspace_redirects_when_unauthenticated(self):
        response=self.client.get('/workspace')
        self.assertEqual(response.status_code,303)
        self.assertEqual(response.headers['location'],'/login')
    def test_csrf_bootstrap_sets_cookie(self):
        response=self.client.get('/api/csrf')
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json()['token'])
        self.assertIn('lexreview_csrf',response.cookies)
if __name__=='__main__':unittest.main()
