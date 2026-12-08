import unittest
from worker import progress_percent, estimate_remaining

class ProgressTests(unittest.TestCase):
    def test_weighted_progress_uses_clause_coverage(self):
        state={"status":"running","total_clauses":24,"primary_completed_clauses":24,"independent_completed_clauses":6,"stage_statuses":{"validation":"completed","extraction":"completed","inventory":"completed"}}
        self.assertEqual(progress_percent(state),53.8)
    def test_only_fully_verified_job_reaches_one_hundred(self):
        state={"status":"running","total_clauses":10,"primary_completed_clauses":10,"independent_completed_clauses":10,"stage_statuses":{k:"completed" for k in ("validation","extraction","inventory","primary","independent","report","mongo","embeddings","qdrant","verification")}}
        self.assertLess(progress_percent(state),100)
        state['status']='complete'
        self.assertEqual(progress_percent(state),100)
    def test_eta_uses_observed_batches_and_returns_range(self):
        state={"status":"running","primary_total_batches":4,"primary_completed_batches":1,"independent_total_batches":2,"independent_completed_batches":0,"batch_duration_samples":[30,40],"stage_statuses":{}}
        low,high,kind=estimate_remaining(state)
        self.assertEqual(kind,'range')
        self.assertLess(low,high)
        self.assertGreater(low,0)
if __name__=='__main__':unittest.main()
