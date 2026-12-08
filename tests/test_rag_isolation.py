import unittest
import rag_service

class Vector(list):
    def tolist(self): return list(self)
class FakeModel:
    def encode(self,text,normalize_embeddings=True): return Vector([0.0]*384)
class FakeClient:
    def query_points(self,*args,**kwargs): self.kwargs=kwargs;return type('Result',(),{'points':[]})()

class RagIsolationTests(unittest.TestCase):
    def setUp(self):
        self.old_model,self.old_client=rag_service._model,rag_service._client
        rag_service._model,rag_service._client=FakeModel(),FakeClient()
    def tearDown(self): rag_service._model,rag_service._client=self.old_model,self.old_client
    def test_retrieval_always_filters_user_contract_report_and_version(self):
        rag_service.retrieve('user-a','contract-a','report-a',3,'question')
        f=rag_service._client.kwargs['query_filter']
        clauses={c.key:c.match.value for c in f.must}
        self.assertEqual(clauses,{'user_id':'user-a','contract_id':'contract-a','report_id':'report-a','report_version':3})
if __name__=='__main__':unittest.main()
