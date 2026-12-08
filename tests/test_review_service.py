import tempfile, unittest
from pathlib import Path
from review_service import validate_document

ROOT=Path(__file__).resolve().parents[1]
class ReviewServiceTests(unittest.TestCase):
    def test_existing_pdf_respects_engine_limits(self):
        result=validate_document(ROOT/'contract1.pdf','contract1.pdf')
        self.assertLessEqual(result['page_count'],10)
        self.assertLessEqual(result['word_count'],5000)
        self.assertEqual(len(result['document_hash']),64)
    def test_rejects_unsupported_extension(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.txt';p.write_text('contract')
            with self.assertRaisesRegex(ValueError,'PDF or DOCX'):
                validate_document(p,'x.txt')
    def test_rejects_bad_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.pdf';p.write_bytes(b'%PDF not a real document')
            with self.assertRaisesRegex(ValueError,'could not be opened'):
                validate_document(p,'bad.pdf')
if __name__=='__main__':unittest.main()
