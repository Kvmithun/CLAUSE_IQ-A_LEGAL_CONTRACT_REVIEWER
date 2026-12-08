# ⚖️ ClauseIQ

### Intelligence in Every Clause.

**AI-Powered Contract Intelligence, Legal Risk Analysis and Evidence-Grounded Legal Assistance**

ClauseIQ is an intelligent contract review platform designed to transform complex legal agreements into structured, understandable and actionable legal insights.

Unlike conventional document summarization tools, ClauseIQ combines multi-stage legal reasoning, independent review, evidence validation, deterministic report generation and Retrieval-Augmented Generation (RAG) to provide a more transparent and reliable contract analysis experience.

---

## 1. Problem Statement

Legal contracts frequently contain complex obligations, ambiguous provisions, commercial restrictions and potentially unfavorable terms that are difficult for individuals and businesses to identify without professional legal assistance.

Existing document analysis approaches face several challenges:

- Generic AI summaries fail to identify clause-level legal risks.
- Large language models may generate unsupported legal interpretations.
- Important contractual obligations can be overlooked.
- Multi-agent systems introduce significant token consumption and processing overhead.
- API rate limits interrupt long-running document analysis.
- Traditional chatbots lack reliable contract-specific context.
- Users have limited visibility into how AI-generated legal conclusions are derived.

ClauseIQ was developed to address these challenges through structured legal analysis, independent verification and evidence-grounded assistance.

---

## 2. Technical Innovation

ClauseIQ moves beyond conventional PDF chatbots by implementing a dedicated legal intelligence pipeline.

### Four-Dimensional Legal Analysis

Contracts are evaluated from four complementary legal perspectives:

| Perspective | Objective |
|---|---|
| Legal Substance and Remedies | Identify contractual obligations, protections, liability and enforcement mechanisms. |
| Commercial Substance and Risk | Evaluate financial exposure, unfavorable terms and business restrictions. |
| Clarity and Interpretation | Identify ambiguous language, undefined terms and interpretation challenges. |
| Accuracy and Consistency | Detect inconsistencies, conflicting provisions and drafting concerns. |

These perspectives are consolidated into a structured review process rather than requiring separate, repetitive analysis of the entire document by every specialist.

### Primary Analysis and Independent Review

The system follows a two-stage legal reasoning approach:

1. The primary analyst evaluates contractual clauses and identifies potential legal concerns.
2. An independent reviewer evaluates the contractual evidence and challenges unsupported interpretations.
3. A deterministic report manager consolidates the results without requiring an additional LLM call.

This architecture separates legal reasoning from report generation and reduces unnecessary model inference.

---

## 3. Engineering Challenges and Evolution

ClauseIQ evolved through multiple architectural iterations, with each iteration addressing limitations identified during real contract testing.

### Challenge 1: Excessive Multi-Agent Processing

**Initial approach**

The original architecture used four specialist AI agents and a supervising agent. Each specialist processed multiple document chunks and performed cross-review operations.

During an early test involving a 30-page contract:

- Approximately 10,000 words were extracted.
- The document was divided into 27 processing windows.
- The architecture generated 108 specialist analysis tasks.
- Repeated context submission increased token consumption.
- Processing was repeatedly interrupted by provider quotas.

**Solution**

The architecture was redesigned around a primary legal analyst, an independent reviewer and a deterministic report manager.

The revised approach:

- Consolidates four legal perspectives into structured analysis.
- Processes clauses instead of repeatedly reviewing arbitrary document chunks.
- Reduces duplicated context.
- Eliminates LLM-based final report formatting.
- Limits the current document scope to a maximum of 10 pages.

**Outcome:** A more manageable legal review architecture with fewer redundant analysis operations.

### Challenge 2: API Rate Limits and Token Management

**Problem**

Repeated LLM calls triggered HTTP 429 errors, provider cooldowns and interrupted contract reviews.

Multiple API credentials did not necessarily provide independent token quotas because provider limits may be shared at the organization level.

**Solution**

A quota-aware scheduling mechanism was introduced to:

- Interpret provider Retry-After headers.
- Track remaining token budgets.
- Maintain model-specific cooldowns.
- Select available compatible models.
- Avoid unnecessary retries during provider restrictions.
- Track API attempts, successful requests and token consumption.

The system uses GPT-OSS models through Groq for legal reasoning.

**Outcome:** Provider restrictions are explicitly incorporated into the processing workflow instead of being treated as ordinary application errors.

**Remaining limitation:** Long provider cooldowns can still occur. Accurate cooldown diagnostics and automatic recovery remain important areas of improvement.

### Challenge 3: Loss of Progress During Interrupted Reviews

**Problem**

When an analysis failed midway through processing, restarting the entire review could repeat completed work and consume additional tokens.

**Solution**

A checkpoint-based processing approach was introduced.

The system preserves completed analysis and tracks:

- Identified contractual clauses.
- Completed primary assessments.
- Completed independent assessments.
- Pending review tasks.
- Processing state.

Interrupted reviews can resume from saved checkpoints instead of starting from the beginning.

**Outcome:** Reduced unnecessary reprocessing and improved recovery from interrupted analysis.

### Challenge 4: Unsupported Legal Findings and Hallucinations

**Problem**

Early LLM-generated findings sometimes:

- Identified missing protections that were already present.
- Misinterpreted contractual exceptions.
- Reported potential contradictions without sufficient context.
- Confused execution dates with effective dates.
- Produced recommendations without adequate supporting evidence.

**Solution**

ClauseIQ introduced evidence-grounded analysis using:

- Unique clause identifiers.
- Source page references.
- Evidence identifiers.
- Extracted contractual quotations.
- Independent assessment.
- Structured finding classifications.

Findings are distinguished as verified, provisional, unresolved or unsupported.

**Outcome:** Legal conclusions become more traceable, and uncertain findings can be separated from independently supported findings.

Independent review improves transparency but does not guarantee legal correctness.

### Challenge 5: Incomplete Clause Coverage

**Problem**

Earlier versions could produce a report without clearly identifying which contractual clauses had been analyzed.

A report containing zero findings could incorrectly appear to indicate a risk-free contract.

**Solution**

A clause inventory and coverage-tracking mechanism was introduced.

The system tracks primary and independent review coverage separately and distinguishes complete reviews from partial reviews.

**Outcome:** Missing analysis is explicitly represented rather than being silently interpreted as an absence of legal risk.

### Challenge 6: Expensive Report Generation

**Problem**

Using another LLM to consolidate and format legal findings introduced additional latency, token consumption and opportunities for unsupported conclusions.

**Solution**

A deterministic report manager was introduced using Python and ReportLab.

The manager transforms structured analysis into:

- Executive summaries.
- Contract particulars.
- Severity-based findings.
- Evidence references.
- Clause assessment tables.
- Negotiation considerations.
- Review coverage information.

**Outcome:** Report generation requires no additional LLM inference.

### Challenge 7: Generic Chatbots Without Contract Context

**Problem**

A conventional chatbot cannot reliably answer questions about a specific contract without access to its contractual context.

Sending the entire document with every question also increases token consumption.

**Solution**

ClauseIQ introduces a Retrieval-Augmented Generation pipeline.

The processed legal review is converted into searchable text chunks and vector embeddings using Sentence Transformers. These embeddings are stored in Qdrant.

When a user asks a question, relevant contract-specific evidence is retrieved and supplied to the language model.

**Outcome:** The chatbot can provide more contextual answers while reducing unnecessary document submission.

### Challenge 8: Managing Multiple Contracts and Conversations

**Problem**

A shared conversation context can cause information from different contracts to become mixed.

**Solution**

The application is designed around contract-specific workspaces and isolated conversations.

MongoDB manages user accounts, contract metadata, report records, processing states and conversation history.

Qdrant retrieval is designed to be scoped using user, contract, report and version identifiers.

**Outcome:** Each contract has its own review report and associated AI conversation.

### Challenge 9: Lack of Processing Transparency

**Problem**

Long-running legal analysis appeared unresponsive when users could not distinguish active processing from provider waiting.

**Solution**

A stage-based processing interface was introduced to display:

- Current processing stage.
- Primary clause coverage.
- Independent review coverage.
- Completed processing batches.
- Elapsed processing time.
- Provider cooldown information.
- Estimated remaining time when sufficient information is available.

**Outcome:** Users receive greater visibility into the contract review lifecycle.

### Challenge 10: Transforming a CLI Tool into a Complete Application

**Problem**

The initial implementation operated through a command-line interface, making document processing and report interaction less accessible.

**Solution**

The system evolved into a FastAPI-powered web application with three dedicated pages:

- Home page.
- Authentication page.
- Contract intelligence workspace.

The workspace integrates document upload, processing progress, report viewing, PDF downloading and contract-specific AI assistance.

**Outcome:** ClauseIQ evolved from an experimental legal analysis script into an integrated legal intelligence application.

---

## 4. System Architecture

```mermaid
flowchart TD
    A[User uploads contract] --> B[FastAPI backend]
    B --> C[Document validation]
    C --> D[Text extraction]
    D --> E[Clause inventory]
    E --> F[Primary legal analysis]
    F --> G[Independent legal review]
    G --> H[Evidence validation]
    H --> I[Deterministic report manager]
    I --> J[PDF and JSON report]
    J --> K[MongoDB and GridFS]
    J --> L[Sentence Transformer embeddings]
    L --> M[Qdrant vector database]
    M --> N[Contract-specific retrieval]
    N --> O[ClauseIQ Assistant]
    O --> P[Evidence-grounded answers]
    F -.-> Q[Quota scheduler and checkpoints]
    G -.-> Q
    Q -.-> F
    Q -.-> G
```

---

## 5. Contract Processing Workflow

| Stage | Responsibility |
|---|---|
| Document validation | Validate document format and supported scope. |
| Text extraction | Extract contractual content and page references. |
| Clause inventory | Identify and organize contractual provisions. |
| Primary analysis | Evaluate clauses across four legal perspectives. |
| Independent review | Assess findings and contractual evidence independently. |
| Report generation | Generate structured legal findings and downloadable reports. |
| MongoDB persistence | Store report records, metadata and processed PDF files. |
| Embedding generation | Convert processed legal content into vector representations. |
| Qdrant indexing | Store searchable contract-specific embeddings. |
| Final verification | Confirm report and retrieval readiness. |

---

## 6. Key Features

### Intelligent Contract Review

- PDF and DOCX document processing.
- Maximum supported document scope of 10 pages.
- Structured clause-level analysis.
- Four-dimensional legal reasoning.
- Independent legal assessment.
- Contract metadata extraction.
- Identification of obligations and contractual protections.
- Actionable negotiation considerations.

### Evidence-Grounded Risk Analysis

Findings are organized using severity classifications:

| Severity | Description |
|---|---|
| Critical | Potentially significant contractual exposure requiring immediate attention. |
| High | Material legal or commercial concerns. |
| Medium | Negotiation or clarification considerations. |
| Low | Limited exposure or drafting improvements. |
| Informational | Relevant observations and contractual context. |

Severity represents an AI-generated assessment, not a definitive legal determination.

### Professional Legal Reports

- Downloadable PDF reports.
- Structured JSON analysis.
- Executive summaries.
- Contract particulars.
- Clause assessment tables.
- Supporting evidence and page references.
- Suggested drafting improvements.
- Review coverage and limitations.

### ClauseIQ Assistant

- Contract-specific conversational assistance.
- Retrieval-Augmented Generation.
- Semantic evidence retrieval.
- Streaming AI responses.
- Clause references and citations.
- Multiple-question handling.
- Persistent conversation history.
- Suggested contract-related questions.

### User Workspace

- User authentication.
- Multiple contract management.
- Individual contract conversations.
- Processing progress visualization.
- Report viewing and downloading.
- Checkpoint-based review recovery.
- Courtroom-inspired visual identity.

---

## 7. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, Vanilla JavaScript |
| Backend | Python, FastAPI, Uvicorn |
| AI inference | Groq API |
| Language models | OpenAI GPT-OSS 120B, GPT-OSS 20B |
| Document processing | PyMuPDF, python-docx |
| Embeddings | Sentence Transformers |
| Embedding model | all-MiniLM-L6-v2 |
| Vector database | Qdrant |
| Application database | MongoDB |
| PDF storage | MongoDB GridFS |
| Report generation | ReportLab |
| AI architecture | Structured legal analysis, independent review, RAG |
| Dependency management | uv |
| Configuration | Environment variables |

---

## 8. Retrieval-Augmented Generation

ClauseIQ uses the processed legal review as the knowledge source for contract-specific assistance.

```mermaid
flowchart LR
    A[Processed legal report] --> B[Text chunks]
    B --> C[Sentence Transformer]
    C --> D[Qdrant]
    E[User question] --> F[Query embedding]
    F --> D
    D --> G[Relevant legal evidence]
    G --> H[Groq LLM]
    E --> H
    H --> I[Grounded response]
```

The retrieval pipeline is designed to reduce repeated document submission and provide relevant evidence for each question.

When available evidence is insufficient, the assistant should communicate uncertainty rather than invent contractual provisions.

---

## 9. Testing and Engineering Observations

The system has been evaluated iteratively using real publicly filed commercial agreements.

One of the primary test documents was a mutual non-disclosure agreement between BioMarin Pharmaceutical Inc. and Inozyme Pharma Inc., obtained from the SEC EDGAR database.

### Development Benchmarks

| Development observation | Recorded result |
|---|---|
| Initial large-document experiment | 30 pages |
| Extracted content | Approximately 10,000 words |
| Initial processing windows | 27 |
| Initial specialist tasks | 108 |
| Subsequent NDA test | 3 pages |
| NDA clause inventory | 24 clauses |
| Later V11 primary review coverage | 21/24 clauses |
| Later V11 independent review coverage | 21/24 clauses |
| Deterministic report manager | Zero additional LLM calls |

These observations represent different development iterations, not a controlled performance comparison.

### Testing Focus

- Contract metadata extraction.
- Clause identification and coverage.
- Legal risk identification.
- Evidence accuracy.
- Independent review reliability.
- Provider quota handling.
- Checkpoint recovery.
- Report generation.
- Database persistence.
- Contract-specific question answering.

---

## 10. Project Structure

```text
ClauseIQ/
├── app.py
├── worker.py
├── legal_contract.py
├── templates/
│   ├── Home page
│   ├── Login page
│   └── Workspace page
├── static/
│   ├── CSS
│   └── JavaScript
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
└── README.md
```

The directory tree represents the main architectural components. Additional database, authentication, retrieval and configuration modules may be present.

---

## 11. Installation and Setup

### Prerequisites

- Python 3.11
- uv package manager
- Groq API credentials
- MongoDB instance
- Qdrant instance

### Install dependencies

```bash
uv sync
```

### Environment configuration

Create a local `.env` file using the application's supported configuration variables.

```env
grok_api_key1=your_groq_api_key
grok_api_key2=your_groq_api_key
grok_api_key3=your_groq_api_key
grok_api_key4=your_groq_api_key
grok_api_key5=your_groq_api_key

MONGODB_URI=your_mongodb_connection_string

QDRANT_URL=your_qdrant_url
QDRANT_API_KEY=your_qdrant_api_key

APP_SECRET_KEY=your_application_secret
APP_ENV=development
```

Generate a secure application secret:

```bash
uv run python -c "import secrets; print(secrets.token_hex(32))"
```

Never commit actual credentials or the `.env` file to GitHub.

### Run the application

```bash
uv run uvicorn app:app --host 127.0.0.1 --port 8000
```

Open:

```text
http://127.0.0.1:8000
```

### Command-line review

The underlying legal analysis engine can also be executed independently:

```bash
uv run python legal_contract.py contract.pdf
```

---

## 12. Data Management and Security

ClauseIQ is designed to separate application data, processed legal reports and semantic retrieval data.

### MongoDB

- User accounts.
- Contract metadata.
- Review job states.
- Structured report records.
- Conversation history.

### GridFS

- Processed legal review PDFs.
- Downloadable report storage.

### Qdrant

- Processed report embeddings.
- Semantic evidence retrieval.
- Contract-specific metadata.

### Security Design

- Environment-based credential management.
- Authenticated contract access.
- User-specific conversation isolation.
- Contract-specific retrieval filtering.
- Temporary handling of original uploaded documents.
- Checkpoint retention for resumable reviews.

These mechanisms require continued integration testing and security validation before production deployment.

---

## 13. Current Limitations

- Contract processing depends on external LLM provider availability and quotas.
- Long provider cooldowns may interrupt analysis.
- Independent review can still produce inaccurate interpretations.
- Scanned documents depend on extraction and OCR quality.
- Partial reviews do not represent comprehensive legal assessments.
- Contract metadata extraction may require additional validation.
- Automated legal risk classification cannot replace professional legal judgment.
- End-to-end recovery, duplicate-worker prevention and storage idempotency require further validation.

---

## 14. Future Enhancements

- Adaptive token-aware clause batching.
- Improved legal exception and cross-reference interpretation.
- Automated contract metadata verification.
- More accurate processing-time estimation.
- Robust automatic quota recovery.
- Database-backed distributed job locking.
- Idempotent report persistence and indexing.
- Contract comparison and version analysis.
- Contract amendment and redlining assistance.
- Jurisdiction-specific legal analysis.
- Legal evaluation datasets and systematic benchmarking.
- Docker-based deployment.
- Production monitoring and observability.
- Comprehensive authentication and security testing.

---

## 15. Key Engineering Achievements

ClauseIQ demonstrates the practical application of:

- Multi-stage AI reasoning architecture.
- Independent LLM-based assessment.
- Evidence-grounded legal analysis.
- Token-aware API scheduling.
- Checkpoint-based fault recovery.
- Structured document processing.
- Deterministic report generation.
- Retrieval-Augmented Generation.
- Semantic vector search.
- Persistent contract-specific conversations.
- Full-stack AI application development.

The project emphasizes reliability, traceability and engineering efficiency rather than relying solely on the capabilities of a language model.

---

## 16. Legal Disclaimer

ClauseIQ is an AI-powered contract analysis and research assistance platform developed for informational, educational and technical demonstration purposes.

It does not provide professional legal advice, guarantee contractual accuracy or replace consultation with a qualified legal professional.

All AI-generated findings, interpretations and drafting recommendations should be independently verified before making legal or commercial decisions.

---

**ClauseIQ — Intelligence in Every Clause.**

*Making complex contracts more understandable, searchable and actionable.*