"""Single async worker that atomically claims persistent MongoDB jobs."""
import asyncio, json, logging, os, shutil, statistics, time
from datetime import timedelta
from pathlib import Path
from subprocess import TimeoutExpired
from bson import ObjectId
from database import get_db, fs, now
from review_service import run_engine
from rag_service import index_report

logger=logging.getLogger(__name__)

STAGES=["Validating document","Extracting contract text","Building clause inventory","Primary legal analysis","Independent legal review","Generating report","Saving processed report to MongoDB","Generating embeddings","Indexing processed report in Qdrant","Ready for questions"]
WEIGHTS={"validation":2,"extraction":3,"inventory":5,"primary":35,"independent":35,"report":5,"mongo":3,"embeddings":5,"qdrant":5,"verification":2}
COMPLETE_REPORT_STATUSES = {"COMPLETE_INDEPENDENT_REVIEW", "COMPLETE_WITH_UNRESOLVED_ISSUES"}


def defer_partial_index(db, jid, cid, report_id, state, quota_paused=False):
    db.reports.update_one({"_id": report_id}, {"$set": {"indexing_status": "deferred", "updated_at": now()}})
    state["stage_statuses"]["mongo"] = "completed"
    state.update(
        status="paused" if quota_paused else "partial",
        current_stage="Review incomplete",
        quota_wait_until=None,
        paused_at=now(),
        error_message=state.get("error_message") or "Resume the remaining review before indexing the report.",
    )
    _store_progress(db, jid, cid, state)

def progress_percent(job):
    state=job.get("stage_statuses",{})
    total=max(1,int(job.get("total_clauses",0)))
    value=0.0
    for key,weight in WEIGHTS.items():
        if state.get(key)=="completed": value+=weight
        elif key=="primary": value+=weight*min(1,job.get("primary_completed_clauses",0)/total)
        elif key=="independent": value+=weight*min(1,job.get("independent_completed_clauses",0)/total)
    if job.get("status")=="complete": return 100
    return round(min(99.0,value),1)

def estimate_remaining(job):
    if job.get("status") in {"complete", "partial", "paused", "incomplete", "failed", "interrupted", "indexing_failed"}:
        return None, None, "stopped"
    until=job.get("quota_wait_until")
    samples=job.get("batch_duration_samples",[])[-12:] or job.get("historical_batch_duration_samples",[])[-24:]
    if not samples: samples=job.get("api_request_duration_samples",[])[-12:]
    if not samples: return None,None,"Waiting for provider quota" if until else "Calculating estimated time..."
    mean=statistics.mean(samples)
    batches=max(0,job.get("primary_total_batches",0)-job.get("primary_completed_batches",0))+max(0,job.get("independent_total_batches",0)-job.get("independent_completed_batches",0))
    remaining=batches*mean
    for key,stage in (("report","report"),("mongo","mongo"),("embeddings","embeddings"),("qdrant","qdrant"),("verification","verification")):
        if job.get("stage_statuses",{}).get(key)!="completed":
            remaining+=job.get("historical_stage_durations",{}).get(stage,0)
    return max(1,int(remaining*.8)),max(1,int(remaining*1.3)),("after_cooldown" if until else "range")

def _store_progress(db,jid,cid,state):
    state["overall_progress"]=progress_percent(state)
    state["completed_stages"]=sum(1 for x in state.get("stage_statuses",{}).values() if x=="completed")
    lo,hi,kind=estimate_remaining(state)
    state["estimated_remaining_min_seconds"]=lo
    state["estimated_remaining_max_seconds"]=hi
    state["estimate_status"]=kind
    started=state.get("started_at")
    if started and state.get("status") in {"running","waiting_quota","indexing"}:
        state["elapsed_seconds"]=int(state.get("accumulated_processing_seconds",0)+(now()-started).total_seconds())
        state["elapsed_frozen"]=False
    elif started and not state.get("elapsed_frozen"):
        state["elapsed_seconds"]=int(state.get("accumulated_processing_seconds",0)+(now()-started).total_seconds())
        state["elapsed_frozen"]=True
    state["updated_at"]=now()
    db.review_jobs.update_one({"_id":jid},{"$set":{k:v for k,v in state.items() if k!="_id"}})
    contract_fields={"status":state.get("status"),"processing_stage":state.get("current_stage"),"active_job_id":jid,"overall_progress":state["overall_progress"],"primary_coverage":state.get("primary_completed_clauses",0),"independent_coverage":state.get("independent_completed_clauses",0),"quota_waiting":state.get("status") in {"waiting_quota", "quota_scheduled"},"estimated_remaining_min_seconds":state.get("estimated_remaining_min_seconds"),"estimated_remaining_max_seconds":state.get("estimated_remaining_max_seconds"),"elapsed_seconds":state.get("elapsed_seconds"),"updated_at":now()}
    db.contracts.update_one({"_id":cid},{"$set":contract_fields})

def _historical_stats(db):
    docs=list(db.review_jobs.find({"status":"complete"},{"batch_duration_samples":1,"stage_durations":1}).sort("completed_at",-1).limit(20))
    batches=[]; stages={}
    for doc in docs:
        batches.extend(doc.get("batch_duration_samples",[]))
        for key,value in doc.get("stage_durations",{}).items(): stages.setdefault(key,[]).append(value)
    return batches[-24:],{key:statistics.mean(values) for key,values in stages.items() if values}

def _coverage(output):
    for cp in output.glob("run-*/checkpoint.json"):
        try:
            d=json.loads(cp.read_text()); return len(d.get("assessments",{})),len(d.get("audits",{}))
        except Exception: pass
    return 0,0

async def process(job):
    db=get_db(); jid=job["_id"]; uid=job["user_id"]; cid=job["contract_id"]
    contract=db.contracts.find_one({"_id":cid,"user_id":uid})
    if not contract:
        db.review_jobs.update_one({"_id":jid},{"$set":{"status":"failed","error_message":"Contract unavailable","updated_at":now()}}); return
    prior_report=db.reports.find_one({"job_id":jid,"user_id":uid,"contract_id":cid})
    if prior_report:
        db.contracts.update_one({"_id":cid},{"$set":{"active_report_id":prior_report["_id"],"status":"indexing","updated_at":now()}})
        await process_index_only({**job,"index_retry_only":True,"report_id":prior_report["_id"]})
        return
    base=Path(job["work_dir"]); source=base/"source"/contract["safe_filename"]; output=base/"engine"
    state={**job,"status":"running","current_stage":"Text extraction","started_at":now(),"paused_at":None,"quota_wait_until":None,"elapsed_frozen":False,"stage_statuses":job.get("stage_statuses",{"validation":"completed","extraction":"pending","inventory":"pending","primary":"pending","independent":"pending","report":"pending","mongo":"pending","embeddings":"pending","qdrant":"pending","verification":"pending"}),"stage_durations":job.get("stage_durations",{}),"batch_duration_samples":job.get("batch_duration_samples",[]),"api_request_duration_samples":job.get("api_request_duration_samples",[]),"total_stages":10,"accumulated_processing_seconds":int(job.get("accumulated_processing_seconds",0))}
    historical_batches,historical_stages=_historical_stats(db)
    if job.get("quota_retry_scheduled"):
        state["accumulated_processing_seconds"] = int(job.get("elapsed_seconds", 0))
    state["quota_retry_scheduled"] = False
    state["quota_retry_reason"] = None
    state["error_message"] = None
    state["heartbeat_at"] = now()
    state["historical_batch_duration_samples"]=historical_batches
    state["historical_stage_durations"]=historical_stages
    _store_progress(db,jid,cid,state)
    proc=None;heartbeat_task=None
    try:
        retry_at = None
        quota_paused=bool(job.get("quota_paused"))
        saved=job.get("pending_report_dir")
        if saved:
            run_dir=Path(saved)
            json_path=run_dir/"final_report.json"; pdf_path=run_dir/"final_report.pdf"
            if not json_path.is_file() or not pdf_path.is_file():
                raise RuntimeError("Saved report artifacts unavailable.")
        else:
            if not source.is_file():
                state["error_message"] = "The temporary source expired. Upload the contract again to restart review."
                raise FileNotFoundError("Temporary review source is unavailable.")
            proc=run_engine(source,output,resume=bool(job.get("resume")))
            engine_deadline = time.monotonic() + 220
            engine_error = None
            async def heartbeat():
                while proc.poll() is None:
                    state["heartbeat_at"]=now(); _store_progress(db,jid,cid,state)
                    await asyncio.sleep(5)
            heartbeat_task=asyncio.create_task(heartbeat())
            quota_paused=False
            while True:
                try:
                    line = await asyncio.wait_for(
                        asyncio.to_thread(proc.stdout.readline),
                        timeout=max(0, engine_deadline - time.monotonic()),
                    )
                except asyncio.TimeoutError:
                    state["error_message"] = "Document processing timed out. Resume will use any saved checkpoint."
                    raise
                if not line:
                    if proc.poll() is not None: break
                    await asyncio.sleep(.02)
                    continue
                if line.startswith("WEB_EVENT|"):
                    try: event=json.loads(line[len("WEB_EVENT|"):])
                    except Exception: event={}
                    kind=event.get("event"); stage=event.get("stage")
                    if kind=="stage_completed":
                        key={"validation":"validation","extraction":"extraction","inventory":"inventory","primary":"primary","review":"independent","report":"report"}.get(stage)
                        if key:
                            state["stage_statuses"][key]="completed"
                            state["stage_durations"][key]=event.get("duration_seconds",0)
                    elif kind=="stage_started":
                        key={"primary":"primary","review":"independent","report":"report"}.get(stage)
                        if key: state["stage_statuses"][key]="in_progress"
                        state["current_stage"]={"primary":"Primary legal analysis","review":"Independent legal review","report":"Deterministic report generation"}.get(stage,state.get("current_stage"))
                    elif kind=="stage_partial":
                        key={"primary":"primary","review":"independent"}.get(stage)
                        if key:
                            state["stage_statuses"][key]="paused"
                            state[key+"_remaining_clauses"]=event.get("remaining_clauses",0)
                    elif kind=="inventory_ready":
                        state["total_clauses"]=event.get("total_clauses",0);state["stage_statuses"]["inventory"]="completed";state["current_stage"]="Primary legal analysis"
                    elif kind=="batch_plan":
                        prefix="primary" if stage=="primary" else "independent"
                        state[prefix+"_total_batches"]=max(state.get(prefix+"_total_batches",0),event.get("total_batches",0))
                        state["current_stage"]="Primary legal analysis" if stage=="primary" else "Independent legal review"
                    elif kind=="clause_validated":
                        prefix="primary" if stage=="primary" else "independent"
                        state[prefix+"_completed_clauses"]=event.get("completed_clauses",state.get(prefix+"_completed_clauses",0))
                    elif kind=="batch_completed":
                        prefix="primary" if stage=="primary" else "independent"
                        state[prefix+"_completed_clauses"]=event.get("completed_clauses",state.get(prefix+"_completed_clauses",0))
                        if event.get("successful_clauses")==event.get("batch_clause_count"):
                            state[prefix+"_completed_batches"]=min(state.get(prefix+"_total_batches",0),state.get(prefix+"_completed_batches",0)+1)
                        duration=event.get("duration_seconds",0)
                        if duration>0: state["batch_duration_samples"]=(state.get("batch_duration_samples",[])+[duration])[-12:]
                    elif kind=="api_success":
                        d=event.get("duration_seconds",0)
                        if d>0: state["api_request_duration_samples"]=(state.get("api_request_duration_samples",[])+[d])[-20:]
                        state["current_model"]=event.get("model")
                        state["model_fallback_active"]=bool(event.get("fallback"))
                        continue
                    elif kind=="quota_wait":
                        state["stage_before_quota"]=state.get("current_stage");state["status"]="waiting_quota";state["quota_wait_seconds"]=state.get("quota_wait_seconds",0)+event.get("seconds",0);state["quota_wait_until"]=now()+timedelta(seconds=event.get("seconds",0));state["current_stage"]="Waiting for provider quota"
                    elif kind=="quota_resumed":
                        state["status"]="running";state["quota_wait_until"]=None;state["current_stage"]=state.get("stage_before_quota") or "Primary legal analysis"
                    elif kind=="review_paused":
                        reason = event.get("reason")
                        if event.get("retry_seconds"):
                            retry_at = now() + timedelta(seconds=max(5, event["retry_seconds"]))
                            state["quota_retry_reason"] = reason
                            if state["current_stage"] != "Waiting for provider quota":
                                state["stage_before_quota"] = state["current_stage"]
                        quota_paused = reason in {"quota_exhausted", "time_budget"}
                        state["quota_wait_until"] = None
                        state["status"] = "running"
                        state["error_message"] = {
                            "quota_exhausted": "Provider quota is unavailable. Resume after the cooldown.",
                            "time_budget": "The review reached its time budget. Resume to finish the remaining analysis.",
                        }.get(reason, "Review coverage is incomplete. Resume from the saved checkpoint.")
                    elif kind=="engine_error":
                        engine_error = event.get("message")
                        continue
                    elif kind=="report_generated":
                        state["stage_statuses"]["report"]="completed";state["current_stage"]="Saving processed report to MongoDB"
                    _store_progress(db,jid,cid,state)
                else:
                    low=line.casefold()
                    if "independent legal review" in low: state["current_stage"]="Independent legal review"
                    elif "primary legal analysis" in low: state["current_stage"]="Primary legal analysis"
                    elif "deterministic report manager" in low: state["current_stage"]="Deterministic report generation"
            proc.stdout.close()
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            if proc.returncode:
                state["error_message"] = engine_error
                raise RuntimeError("Review engine exited unsuccessfully.")
            run_dirs=sorted(output.glob("run-*"))
            if not run_dirs: raise RuntimeError("Review engine did not create a report.")
            run_dir=run_dirs[-1]; json_path=run_dir/"final_report.json"; pdf_path=run_dir/"final_report.pdf"
            if not json_path.exists() or not pdf_path.exists(): raise RuntimeError("Review output is incomplete; checkpoint retained for resume.")
            state["quota_paused"]=quota_paused
            state["pending_report_dir"]=str(run_dir)
            _store_progress(db,jid,cid,state)
        report=json.loads(json_path.read_text())
        complete=report.get("status") in COMPLETE_REPORT_STATUSES
        if retry_at and not complete:
            coverage = report["coverage"]
            state["primary_completed_clauses"] = coverage["primary"]
            state["independent_completed_clauses"] = coverage["independent"]
            state["pending_finding_count"] = len(coverage["pending_findings"])
            progressed = any(
                state.get(key, 0) > job.get(key, 0)
                for key in ("primary_completed_clauses", "independent_completed_clauses")
            ) or state["pending_finding_count"] < job.get("pending_finding_count", 0)
            attempts = 0 if progressed else job.get("automatic_retry_streak", 0) + 1
            if attempts < 3:
                state.update(
                    status="quota_scheduled",
                    current_stage="Waiting to resume review",
                    quota_wait_until=retry_at,
                    quota_retry_scheduled=True,
                    automatic_retry_streak=attempts,
                    pending_report_dir=None,
                    resume=True,
                    error_message=None,
                )
                state["stage_statuses"]["report"] = "pending"
                _store_progress(db, jid, cid, state)
                return
            state["error_message"] = "Automatic retries made no progress. Check Groq quota and resume when it is available."
        mongo_started=time.monotonic();state["current_stage"]="Saving processed report to MongoDB";state["stage_statuses"]["mongo"]="in_progress";_store_progress(db,jid,cid,state)
        version=(db.reports.find_one({"contract_id":cid},sort=[("report_version",-1)]) or {}).get("report_version",0)+1
        pdf_id=ObjectId(str(jid))
        if not fs().exists(pdf_id):
            with pdf_path.open("rb") as pdf_handle:
                fs().put(pdf_handle,_id=pdf_id,filename=f"{contract['title']}-review.pdf",metadata={"user_id":str(uid),"contract_id":str(cid),"report_version":version})
        severities={k:0 for k in ("critical","high","medium","low","informational")}
        for group in ("verified","provisional","unresolved","unsupported"):
            for finding in report.get(group,[]):
                level=str(finding.get("severity","informational")).lower()
                if level in severities: severities[level]+=1
        report_doc={"user_id":uid,"contract_id":cid,"job_id":jid,"report_version":version,"processed_pdf_file_id":pdf_id,"review_json":report,"metadata":report.get("metadata",{}),"severity_summary":severities,"review_status":report.get("status","INCOMPLETE"),"indexing_status":"pending","created_at":now(),"updated_at":now()}
        rid=db.reports.insert_one(report_doc).inserted_id
        state["stage_durations"]["mongo"]=round(time.monotonic()-mongo_started,2)
        state["report_id"]=rid
        db.contracts.update_one({"_id":cid},{"$set":{"active_report_id":rid,"contract_type":report.get("contract_type","Unknown"),"review_version":version,"status":"indexing","updated_at":now()}})
        if not complete:
            defer_partial_index(db, jid, cid, rid, state, quota_paused)
            return
        state["stage_statuses"]["mongo"]="completed";state["current_stage"]="Generating embeddings";state["status"]="indexing";_store_progress(db,jid,cid,state)
        async def index_heartbeat():
            while state.get("status")=="indexing":
                state["heartbeat_at"]=now();_store_progress(db,jid,cid,state)
                await asyncio.sleep(5)
        index_heartbeat_task=asyncio.create_task(index_heartbeat())
        index_started=time.monotonic();embedding_started=index_started;qdrant_started=None
        def index_progress(stage_name, count):
            nonlocal qdrant_started
            key={"embeddings_generated":"embeddings","qdrant_indexed":"qdrant","final_verified":"verification"}.get(stage_name,"verification")
            if stage_name=="embeddings_generated":
                state["stage_durations"]["embeddings"]=round(time.monotonic()-embedding_started,2);qdrant_started=time.monotonic()
            elif stage_name=="qdrant_indexed" and qdrant_started is not None:
                state["stage_durations"]["qdrant"]=round(time.monotonic()-qdrant_started,2);qdrant_started=time.monotonic()
            elif stage_name=="final_verified" and qdrant_started is not None:
                state["stage_durations"]["verification"]=round(time.monotonic()-qdrant_started,2)
            state["stage_statuses"][key]="completed"
            state["current_stage"]={"embeddings":"Generating embeddings","qdrant":"Indexing processed report in Qdrant","verification":"Final verification"}[key]
            state[key+"_count"]=count
            _store_progress(db,jid,cid,state)
        try:
            count=await asyncio.to_thread(index_report,str(uid),str(cid),str(rid),version,report,index_progress)
            db.reports.update_one({"_id":rid},{"$set":{"indexing_status":"completed","indexed_chunks":count,"updated_at":now()}})
            state["stage_statuses"]["verification"]="completed" if count>0 else "failed"
            state["current_stage"]="Final verification";state["report_status"]=report.get("status")
            state["status"]="complete" if complete else ("paused" if quota_paused else "partial")
            state["completed_at"]=now() if complete else None
            state["paused_at"]=None if complete else now()
            state["error_message"]=None if complete else (state.get("error_message") or "Review report indexed; legal review coverage remains incomplete.")
            state["current_stage"]="Ready for questions" if count else "Final verification"
            _store_progress(db,jid,cid,state)
            db.contracts.update_one({"_id":cid},{"$set":{"status":"complete" if complete else ("paused" if quota_paused else "incomplete"),"processing_stage":state["current_stage"],"updated_at":now()}})
        except Exception as exc:
            logger.warning("Report indexing failed (job %s; %s)", jid, type(exc).__name__)
            db.reports.update_one({"_id":rid},{"$set":{"indexing_status":"failed","updated_at":now()}})
            state["stage_statuses"]["qdrant"]="failed"
            state["status"]="indexing_failed";state["current_stage"]="Qdrant indexing failed";state["error_message"]="Report saved. Indexing failed; retry indexing without rerunning legal analysis.";state["paused_at"]=now();_store_progress(db,jid,cid,state)
            db.contracts.update_one({"_id":cid},{"$set":{"status":"indexing_failed","updated_at":now()}})
        finally:
            index_heartbeat_task.cancel()
            await asyncio.gather(index_heartbeat_task,return_exceptions=True)
        if complete: shutil.rmtree(base,ignore_errors=True)
    except Exception as exc:
        failed_stage=state.get("current_stage") or "review processing"
        logger.exception("Review job failed during %s (job %s; %s)",failed_stage,str(jid),type(exc).__name__)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.to_thread(proc.wait, timeout=3)
            except TimeoutExpired:
                proc.kill()
                await asyncio.to_thread(proc.wait)
        if heartbeat_task and not heartbeat_task.done():
            heartbeat_task.cancel()
        failed_key={"Primary legal analysis":"primary","Independent legal review":"independent","Deterministic report generation":"report","Saving processed report to MongoDB":"mongo","Generating embeddings":"embeddings","Indexing processed report in Qdrant":"qdrant","Final verification":"verification"}.get(state.get("current_stage"))
        if failed_key: state["stage_statuses"][failed_key]="failed"
        state["status"]="failed"
        state["error_message"]=(state.get("error_message") or ("The review report was generated, but saving it to MongoDB failed. The checkpoint is preserved; check the database connection before resuming." if failed_stage=="Saving processed report to MongoDB" else f"Processing stopped during {failed_stage}. Resume is available if the temporary source remains."))
        state["paused_at"]=now();_store_progress(db,jid,cid,state)
        db.contracts.update_one({"_id":cid},{"$set":{"status":"failed","error_message":state["error_message"],"updated_at":now()}})


async def process_index_only(job):
    db=get_db();jid=job["_id"];uid=job["user_id"];cid=job["contract_id"]
    contract=db.contracts.find_one({"_id":cid,"user_id":uid})
    if not contract or not contract.get("active_report_id"): return
    report=db.reports.find_one({"_id":contract["active_report_id"],"user_id":uid,"contract_id":cid})
    if not report: return
    state={**job,"status":"indexing","current_stage":"Generating embeddings","started_at":now(),"elapsed_frozen":False,"accumulated_processing_seconds":int(job.get("accumulated_processing_seconds",0)),"stage_statuses":job.get("stage_statuses",{}),"stage_durations":job.get("stage_durations",{}),"total_stages":10}
    if report.get("review_status") not in COMPLETE_REPORT_STATUSES:
        state["error_message"] = None
        defer_partial_index(db, jid, cid, report["_id"], state, job.get("quota_paused", False))
        return
    _store_progress(db,jid,cid,state)
    def on_progress(stage_name,count):
        key={"embeddings_generated":"embeddings","qdrant_indexed":"qdrant","final_verified":"verification"}.get(stage_name,"verification")
        state["stage_statuses"][key]="completed";state[key+"_count"]=count
        state["current_stage"]={"embeddings":"Generating embeddings","qdrant":"Indexing processed report in Qdrant","verification":"Final verification"}[key]
        _store_progress(db,jid,cid,state)
    try:
        count=await asyncio.to_thread(index_report,str(uid),str(cid),str(report["_id"]),report["report_version"],report["review_json"],on_progress)
        db.reports.update_one({"_id":report["_id"]},{"$set":{"indexing_status":"completed","indexed_chunks":count,"updated_at":now()}})
        full=report.get("review_status") in {"COMPLETE_INDEPENDENT_REVIEW","COMPLETE_WITH_UNRESOLVED_ISSUES"}
        state.update({"status":"complete" if full else "partial","current_stage":"Ready for questions","completed_at":now() if full else None,"paused_at":None if full else now(),"error_message":None if full else "Report indexed; legal review remains partial."})
        _store_progress(db,jid,cid,state)
        db.contracts.update_one({"_id":cid},{"$set":{"status":"complete" if full else "incomplete","processing_stage":"Ready for questions","updated_at":now()}})
        if full and job.get("work_dir"): shutil.rmtree(job["work_dir"],ignore_errors=True)
    except Exception as exc:
        logger.warning("Report reindexing failed (job %s; %s)", jid, type(exc).__name__)
        db.reports.update_one({"_id":report["_id"]},{"$set":{"indexing_status":"failed","updated_at":now()}})
        state["stage_statuses"]["qdrant"]="failed"
        state.update({"status":"indexing_failed","current_stage":"Qdrant indexing failed","error_message":"Report saved. Retry indexing without rerunning legal analysis.","paused_at":now()});_store_progress(db,jid,cid,state)
        db.contracts.update_one({"_id":cid},{"$set":{"status":"indexing_failed","updated_at":now()}})

async def worker_loop(stop):
    last_cleanup=now()
    recovered=False
    while not stop.is_set():
        try:
            db=get_db()
            if not recovered:
                # Checkpoints remain on disk and are safe to retry after a restart.
                for stale in db.review_jobs.find({"status":{"$in":["running","claiming","indexing","waiting_quota"]}}):
                    started=stale.get("started_at")
                    accumulated=int(stale.get("accumulated_processing_seconds",0))
                    if started: accumulated+=max(0,int((now()-started).total_seconds()))
                    indexing_only=stale.get("status")=="indexing" or bool(db.reports.find_one({"job_id":stale["_id"],"user_id":stale["user_id"],"contract_id":stale["contract_id"]},{"_id":1}))
                    db.review_jobs.update_one({"_id":stale["_id"]},{"$set":{"status":"queued","resume":not indexing_only,"index_retry_only":indexing_only,"accumulated_processing_seconds":accumulated,"error_message":"Recovered after worker restart; checkpoint retained.","updated_at":now()}})
                recovered=True
            if (now()-last_cleanup).total_seconds()>3600:
                cutoff=now()-timedelta(days=int(os.getenv("TEMP_JOB_TTL_DAYS","7")))
                expired=db.review_jobs.find({"status":{"$in":["complete","incomplete","failed","indexing_failed"]},"updated_at":{"$lt":cutoff}}, {"work_dir":1})
                for item in expired:
                    if item.get("work_dir"): shutil.rmtree(item["work_dir"],ignore_errors=True)
                last_cleanup=now()
            job=db.review_jobs.find_one_and_update(
                {"$or": [{"status": "queued"}, {"status": "quota_scheduled", "quota_wait_until": {"$lte": now()}}]},
                {"$set": {"status": "claiming", "updated_at": now()}},
                sort=[("created_at",1)], return_document=True,
            )
            if job:
                if job.get("index_retry_only"): await process_index_only(job)
                else: await process(job)
            else: await asyncio.wait_for(stop.wait(),timeout=1.0)
        except asyncio.TimeoutError:
            pass
        except Exception:
            # Do not include connection details or credentials in logs; retry the worker loop.
            try: await asyncio.wait_for(stop.wait(),timeout=5.0)
            except asyncio.TimeoutError: pass
