"""Local embeddings, contract-scoped Qdrant indexing and retrieval."""
import os, re, uuid
from threading import Lock
from qdrant_client import QdrantClient, models

_model=None; _client=None
_resources_lock = Lock()
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
FILTER_INDEXES = {
    "user_id": models.PayloadSchemaType.KEYWORD,
    "contract_id": models.PayloadSchemaType.KEYWORD,
    "report_id": models.PayloadSchemaType.KEYWORD,
    "report_version": models.PayloadSchemaType.INTEGER,
}

class MiniLMOnnx:
    def __init__(self):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(DEFAULT_EMBEDDING_MODEL, threads=1)

    def get_sentence_embedding_dimension(self):
        return 384

    def encode(self, documents, normalize_embeddings=True):
        from numpy import stack

        single = isinstance(documents, str)
        vectors = stack(list(self.model.embed([documents] if single else documents, batch_size=4)))
        return vectors[0] if single else vectors


def resources():
    global _model, _client
    with _resources_lock:
        if _client is None:
            url = os.getenv("QDRANT_URL", "").strip()
            key = os.getenv("QDRANT_API_KEY", "").strip()
            if not url or url.startswith("YOUR_"):
                raise RuntimeError("Qdrant is not configured.")
            _client = QdrantClient(url=url, api_key=key or None, timeout=20)
        if _model is None:
            model_name = os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
            if os.getenv("RENDER") == "true" and model_name == DEFAULT_EMBEDDING_MODEL:
                _model = MiniLMOnnx()
            else:
                from sentence_transformers import SentenceTransformer

                try:
                    _model = SentenceTransformer(model_name, device="cpu", local_files_only=True)
                except OSError:
                    _model = SentenceTransformer(model_name, device="cpu")
        return _model, _client

def chunks(report):
    result=[]
    evidence_rows=report.get("evidence",{})
    if isinstance(evidence_rows,list):
        evidence_map={str(item.get("id")):item for item in evidence_rows if isinstance(item,dict)}
    else:
        evidence_map=evidence_rows if isinstance(evidence_rows,dict) else {}
    clause_map={str(item.get("id")):item.get("ref",item.get("id")) for item in report.get("clauses",[]) if isinstance(item,dict)}
    def add(text, **meta):
        words=text.split()
        for start in range(0,len(words),380):
            part=" ".join(words[start:start+420])
            if part: result.append((part,meta))
    for key in ("summary","contract_overview"):
        if report.get(key): add(str(report[key]), section=key)
    for group in ("verified","provisional","unresolved"):
        for i,item in enumerate(report.get(group,[])):
            evidence_text=[]
            evidence_ids=item.get("evidence",[])
            page_refs=[]
            for eid in item.get("evidence",[]):
                source=evidence_map.get(eid,{})
                if source:
                    evidence_text.append(f"{eid} (Clause {source.get('reference',source.get('clause',''))}, page {source.get('page','—')}): {source.get('text','')}")
                    if source.get("page") is not None: page_refs.append(source["page"])
            text="\n".join([item.get("title", ""),item.get("concern", ""),item.get("impact", ""),item.get("action", ""),item.get("amendment", ""),"Original evidence: "+" | ".join(evidence_text)])
            clauses=[clause_map.get(str(ref),str(ref)) for ref in item.get("clauses",[])]
            add(text,section=group,clause="; ".join(clauses),page_refs=sorted(set(page_refs)),evidence_ids=evidence_ids,finding_id=str(item.get("id",i)),severity=item.get("severity",""),verification=group)
    for key in ("assessments","audits"):
        for cid,item in report.get(key,{}).items():
            if isinstance(item,dict):
                add(f"Clause {clause_map.get(cid,cid)} — {key}: {item}",section=key,clause=str(clause_map.get(cid,cid)))
    for eid,item in evidence_map.items():
        if isinstance(item,dict) and item.get("text"):
            add(str(item["text"]),section="source_evidence",evidence_ids=[eid],clause=str(item.get("reference",item.get("clause",""))),page_refs=[item["page"]] if isinstance(item.get("page"),int) else [])
    for item in report.get("metadata",{}).items(): add(f"{item[0]}: {item[1]}",section="metadata")
    return result

def index_report(user_id,contract_id,report_id,version,report,progress=None):
    model,client=resources(); collection=os.getenv("QDRANT_COLLECTION","legal_contract_reviews")
    dim=model.get_sentence_embedding_dimension()
    if not client.collection_exists(collection): client.create_collection(collection,vectors_config=models.VectorParams(size=dim,distance=models.Distance.COSINE))
    schema = client.get_collection(collection).payload_schema or {}
    for field, field_type in FILTER_INDEXES.items():
        if field not in schema:
            client.create_payload_index(
                collection, field_name=field, field_schema=field_type, wait=True
            )
    rows=chunks(report)
    if not rows: raise RuntimeError("The report did not contain indexable text.")
    vectors=model.encode([r[0] for r in rows],normalize_embeddings=True).tolist(); points=[]
    if progress: progress("embeddings_generated",len(vectors))
    for i,((content,meta),vector) in enumerate(zip(rows,vectors)):
        point_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f"{user_id}:{contract_id}:{report_id}:{version}:{i}"))
        points.append(models.PointStruct(id=point_id,vector=vector,payload={"user_id":str(user_id),"contract_id":str(contract_id),"report_id":str(report_id),"report_version":int(version),"chunk_id":i,"text":content,**meta}))
    client.upsert(collection,points,wait=True)
    if progress: progress("qdrant_indexed",len(points))
    condition=models.Filter(must=[models.FieldCondition(key="user_id",match=models.MatchValue(value=str(user_id))),models.FieldCondition(key="contract_id",match=models.MatchValue(value=str(contract_id))),models.FieldCondition(key="report_id",match=models.MatchValue(value=str(report_id))),models.FieldCondition(key="report_version",match=models.MatchValue(value=int(version)))])
    indexed=client.count(collection,count_filter=condition,exact=True).count
    if indexed<len(points): raise RuntimeError("Qdrant index verification found missing report chunks.")
    if progress: progress("final_verified",indexed)
    return indexed

def retrieve(user_id,contract_id,report_id,version,question,limit=5):
    model,client=resources(); collection=os.getenv("QDRANT_COLLECTION","legal_contract_reviews")
    vector=model.encode(question,normalize_embeddings=True).tolist()
    f=models.Filter(must=[models.FieldCondition(key="user_id",match=models.MatchValue(value=str(user_id))),models.FieldCondition(key="contract_id",match=models.MatchValue(value=str(contract_id))),models.FieldCondition(key="report_id",match=models.MatchValue(value=str(report_id))),models.FieldCondition(key="report_version",match=models.MatchValue(value=int(version)))])
    return client.query_points(collection,query=vector,query_filter=f,limit=limit,with_payload=True).points

def delete_contract(user_id,contract_id):
    global _client
    if _client is None and not os.getenv("QDRANT_URL"): return
    if _client is None:
        _client=QdrantClient(url=os.getenv("QDRANT_URL"),api_key=os.getenv("QDRANT_API_KEY") or None,timeout=20)
    _client.delete(os.getenv("QDRANT_COLLECTION","legal_contract_reviews"),points_selector=models.FilterSelector(filter=models.Filter(must=[models.FieldCondition(key="user_id",match=models.MatchValue(value=str(user_id))),models.FieldCondition(key="contract_id",match=models.MatchValue(value=str(contract_id)))])),wait=True)
