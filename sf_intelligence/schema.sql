CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS document_registry (
    doc_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_name TEXT NOT NULL,
    file_sha256 VARCHAR(64) UNIQUE NOT NULL,
    circular_number VARCHAR(64) DEFAULT 'GENERAL',
    department VARCHAR(64) DEFAULT 'Operations',
    effective_date DATE DEFAULT CURRENT_DATE,
    access_tier VARCHAR(32) DEFAULT 'general',
    policy_status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (policy_status IN ('ACTIVE', 'SUPERSEDED')),
    chunk_count INT DEFAULT 0,
    ingest_status VARCHAR(20) DEFAULT 'QUEUED' CHECK (ingest_status IN ('QUEUED', 'PROCESSING', 'INDEXED', 'FAILED')),
    error_message TEXT,
    indexed_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_doc_registry_status ON document_registry(ingest_status);
CREATE INDEX IF NOT EXISTS idx_doc_registry_circular ON document_registry(circular_number);

CREATE TABLE IF NOT EXISTS sme_review_queue (
    ticket_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    canonical_query TEXT NOT NULL,
    query_embedding VECTOR(1024) NOT NULL,
    closest_rag_answer TEXT,
    confidence_score NUMERIC(4,3) NOT NULL,
    access_tier VARCHAR(32) DEFAULT 'general',
    ask_count INT DEFAULT 1,
    status VARCHAR(20) DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    sme_corrected_answer TEXT,
    circular_number VARCHAR(64),
    supersedes_circular VARCHAR(64),
    reviewed_by TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sme_status ON sme_review_queue(status);
CREATE INDEX IF NOT EXISTS idx_sme_hnsw ON sme_review_queue USING hnsw (query_embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS guardrail_blocklist (
    block_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rejected_query TEXT NOT NULL,
    query_embedding VECTOR(1024) NOT NULL,
    domain_category VARCHAR(64) DEFAULT 'out_of_scope',
    added_by_sme TEXT DEFAULT 'system',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guardrail_hnsw ON guardrail_blocklist USING hnsw (query_embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS security_audit_logs (
    log_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trace_id VARCHAR(24),
    user_role VARCHAR(32) DEFAULT 'general',
    raw_query_masked TEXT NOT NULL,
    block_layer VARCHAR(32) NOT NULL,
    block_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON security_audit_logs(created_at DESC);

CREATE TABLE IF NOT EXISTS security_incidents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_email VARCHAR(254) NOT NULL,
    user_role VARCHAR(32) DEFAULT 'general',
    branch VARCHAR(64) DEFAULT '',
    malicious_query TEXT NOT NULL,
    attack_type VARCHAR(48) NOT NULL,
    trace_id VARCHAR(24),
    escalated_to_manager BOOLEAN DEFAULT FALSE,
    escalation_channel VARCHAR(16),
    source VARCHAR(16) DEFAULT 'chat',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_incidents_created ON security_incidents(created_at DESC);
