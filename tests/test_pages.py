from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
class PageStructureTests(unittest.TestCase):
    def test_exactly_three_main_html_pages(self):
        pages=sorted(p.name for p in (ROOT/'templates').glob('*.html'))
        self.assertEqual(pages,['index.html','login.html','workspace.html'])
    def test_no_frontend_frameworks_in_templates_or_assets(self):
        contents='\n'.join(p.read_text() for folder in ('templates','static/js') for p in (ROOT/folder).rglob('*') if p.is_file())
        for term in ('react','vue','angular','next.js'):
            self.assertNotIn(term,contents.lower())
    def test_workspace_contains_live_chat_and_processing_details(self):
        page=(ROOT/'templates/workspace.html').read_text()
        for marker in ('Contract AI Assistant','Preparing your contract AI assistant','Processing details','overall-bar','assistant-tab','retry-indexing'):
            self.assertIn(marker,page)
    def test_progress_ui_uses_job_status_and_existing_elements(self):
        script=(ROOT/'static/js/workspace.js').read_text()
        self.assertNotIn("$('.loader')",script)
        self.assertIn("statusLabel(c.job?.status||c.status)",script)
        self.assertIn("const quota=j.status==='waiting_quota'",script)
        self.assertIn("$('#assistant-tab').hidden=true",script)

if __name__=='__main__':unittest.main()
