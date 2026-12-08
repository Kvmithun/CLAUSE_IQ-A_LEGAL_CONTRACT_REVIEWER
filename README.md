# ClauseIQ

**Intelligence in Every Clause.**

ClauseIQ is a contract review workspace. Upload a PDF or DOCX, follow the primary analysis and independent review, then inspect evidence-linked findings, download a branded PDF, or ask follow-up questions in the ClauseIQ Assistant.

The app uses FastAPI, Jinja templates, and vanilla JavaScript. Groq runs the review and answers questions. MongoDB stores accounts, jobs, reports, and conversation history. Qdrant indexes evidence using locally generated embeddings.

## Run locally

You need Python 3.11, `uv`, and access to MongoDB, Qdrant, and Groq. Scanned PDFs require Tesseract with English language data.

Create or update the private `.env` in the project root. Use your existing credentials and keep the file out of version control.

```dotenv
MONGODB_URI=<your-mongodb-connection-string>
MONGODB_DATABASE=legal_contract_intelligence
QDRANT_URL=<your-qdrant-url>
QDRANT_API_KEY=<your-qdrant-key-if-required>
QDRANT_COLLECTION=legal_contract_reviews
GROQ_API_KEY=<your-groq-key>
APP_SECRET_KEY=<a-long-random-secret>
APP_ENV=development
```

If `grok_api_key1` through `grok_api_key5` are already configured, the app checks those variables before `GROQ_API_KEY`. `GROQ_MODEL` and `GROQ_FALLBACK_MODEL` select the review and chat models.

```sh
uv sync
uv run uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [ClauseIQ](http://127.0.0.1:8000/) and create an account. The review worker starts with the web server. For MongoDB Atlas, add the public outbound IP of the machine running ClauseIQ to the project's IP access list. Use HTTPS and set `APP_ENV=production` in production to enable secure session cookies.

## Review workflow

1. Upload a PDF or DOCX. PDFs are limited to 10 pages, both formats are limited to 5,000 words, and the default upload limit is 20 MB.
2. Track extraction, clause inventory, primary analysis, independent review, report generation, and indexing in the workspace.
3. View report, Download PDF, and Ask AI become available once the full review is complete and its search index has been verified.
4. Use **Resume review** to continue an incomplete review from its checkpoint. Use **Retry indexing** to rebuild a failed report index without rerunning the analysis.

The web worker gives extraction and analysis a 190-second budget before generating the available report. Report storage, embeddings, and indexing follow. Actual completion time depends on document complexity, OCR, provider quota, and service latency.

## ClauseIQ Assistant

The assistant streams answers and formats multi-question requests as numbered sections. It searches the selected report for evidence and includes clause and page references when available. Ask it what obligations survive termination or which clause to negotiate first, and request citations to the relevant wording.

ClauseIQ provides AI-assisted contract information. A completed review can still contain unresolved findings.

## Storage and privacy

- MongoDB stores reports and job state. GridFS stores generated PDFs.
- Qdrant searches are scoped to the signed-in user, contract, report, and report version.
- Uploads and checkpoints are stored locally during processing. Successful reviews remove the temporary source. Incomplete reviews need the source and checkpoint to resume.
- Contract content is sent to the configured Groq provider for analysis. Ask AI sends retrieved evidence and recent conversation context to the provider to answer questions.

## Command-line review

The V11 review engine can also run independently of the web interface.

```sh
uv run python legal_contract.py contract1.pdf --output-dir reviews
uv run python legal_contract.py contract1.pdf --output-dir reviews --resume
```
