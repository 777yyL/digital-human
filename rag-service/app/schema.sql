CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE IF NOT EXISTS rag_schema_version (version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS rag_models (
 id uuid PRIMARY KEY, name text NOT NULL UNIQUE, kind text NOT NULL,
 base_url text NOT NULL, model text NOT NULL, credential_env text NOT NULL,
 parameters jsonb NOT NULL DEFAULT '{}', enabled boolean NOT NULL DEFAULT true,
 fingerprint text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rag_keys (
 id uuid PRIMARY KEY, name text NOT NULL, digest text NOT NULL UNIQUE,
 namespace text NOT NULL, scopes jsonb NOT NULL, enabled boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rag_kbs (
 id uuid PRIMARY KEY, namespace text NOT NULL, name text NOT NULL,
 embedding_model_id uuid NOT NULL REFERENCES rag_models(id),
 chunk_size integer NOT NULL, chunk_overlap integer NOT NULL, strategy text NOT NULL,
 max_documents integer NOT NULL DEFAULT 30, max_bytes bigint NOT NULL DEFAULT 314572800,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(namespace,name)
);
CREATE TABLE IF NOT EXISTS rag_documents (
 id uuid PRIMARY KEY, kb_id uuid NOT NULL REFERENCES rag_kbs(id) ON DELETE CASCADE,
 filename text NOT NULL, digest text NOT NULL, byte_size bigint NOT NULL,
 pages jsonb NOT NULL, metadata jsonb NOT NULL DEFAULT '{}', enabled boolean NOT NULL DEFAULT true,
 status text NOT NULL DEFAULT 'UPLOADED', fingerprint text, error text,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(kb_id,digest)
);
CREATE TABLE IF NOT EXISTS rag_chunks (
 id uuid PRIMARY KEY, kb_id uuid NOT NULL REFERENCES rag_kbs(id) ON DELETE CASCADE,
 document_id uuid NOT NULL REFERENCES rag_documents(id) ON DELETE CASCADE,
 ordinal integer NOT NULL, content text NOT NULL, page integer, start_offset integer NOT NULL,
 end_offset integer NOT NULL, embedding vector NOT NULL, search_text tsvector NOT NULL,
 fingerprint text NOT NULL, UNIQUE(document_id,ordinal)
);
CREATE INDEX IF NOT EXISTS rag_chunks_kb ON rag_chunks(kb_id);
CREATE INDEX IF NOT EXISTS rag_chunks_terms ON rag_chunks USING gin(search_text);
CREATE INDEX IF NOT EXISTS rag_document_metadata ON rag_documents USING gin(metadata);
CREATE TABLE IF NOT EXISTS rag_jobs (
 id uuid PRIMARY KEY, document_id uuid NOT NULL REFERENCES rag_documents(id) ON DELETE CASCADE,
 status text NOT NULL DEFAULT 'QUEUED', progress integer NOT NULL DEFAULT 0,
 lease_token uuid, lease_until timestamptz, error text,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS rag_one_active_job ON rag_jobs(document_id) WHERE status IN ('QUEUED','RUNNING');
CREATE TABLE IF NOT EXISTS rag_usage (
 id bigserial PRIMARY KEY, model_id uuid REFERENCES rag_models(id) ON DELETE SET NULL,
 model text NOT NULL, kind text NOT NULL, namespace text, input_tokens bigint, output_tokens bigint,
 characters integer, audio_seconds double precision, latency_ms integer NOT NULL,
 success boolean NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rag_traces (
 id uuid PRIMARY KEY, namespace text NOT NULL, query_hash text NOT NULL, kb_ids jsonb NOT NULL,
 mode text NOT NULL, hit_ids jsonb NOT NULL, elapsed_ms integer NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rag_feedback (
 id uuid PRIMARY KEY, trace_id uuid NOT NULL REFERENCES rag_traces(id) ON DELETE CASCADE,
 relevant boolean NOT NULL, note text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO rag_schema_version(version) VALUES(1) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS exhibit_entries (
 id uuid PRIMARY KEY, kind text NOT NULL, title text NOT NULL, content text NOT NULL,
 position integer NOT NULL, enabled boolean NOT NULL DEFAULT true, audio bytea, audio_type text
);
DO $seed$
BEGIN
IF NOT EXISTS (SELECT 1 FROM rag_schema_version WHERE version=2) THEN
 INSERT INTO exhibit_entries(id,kind,title,content,position) VALUES
 (gen_random_uuid(),'startup','安全文化','欢迎来到安全生产体验中心。参观前，请先观察入口处的疏散示意图，记住最近的安全出口。体验过程中如有不适，请及时告诉现场工作人员。',1),
 (gen_random_uuid(),'startup','体验中心前言','今天我们将依次走进风险辨识、个人防护和应急疏散三个展区。每到一处，您可以选择展区讲解，也可以向讲解员提问。',2),
 (gen_random_uuid(),'area','风险辨识区','请观察展板上的作业场景，找出通道占用和警示标识缺失的位置，再对照展板说明核对。',10),
 (gen_random_uuid(),'area','个人防护区','请在工作人员指导下观察安全帽的帽壳、帽衬和下颌带。体验用品仅用于展示，现场作业请按岗位要求选用防护用品。',20),
 (gen_random_uuid(),'area','应急疏散区','请在疏散示意图上找到当前位置、安全出口和集合点，再跟随现场引导完成模拟疏散。',30),
 (gen_random_uuid(),'faq','参观从哪里开始？','请先听入口处的安全文化和体验中心前言，再进入风险辨识区。',40),
 (gen_random_uuid(),'faq','如何重新听一段讲解？','请在展区选择对应讲解，再使用播放控件重新播放。',41),
 (gen_random_uuid(),'faq','体验中遇到问题怎么办？','请暂停体验并联系现场工作人员。',42);
 INSERT INTO rag_schema_version(version) VALUES(2);
END IF;
END $seed$;

DO $preset$
DECLARE emb uuid := gen_random_uuid(); library uuid := gen_random_uuid();
        sample text := '体验中心参观指南（示例）'||chr(10)||'开场讲解依次介绍安全文化与体验中心前言。参观路线依次为风险辨识区、个人防护区、应急疏散区。体验前请查看现场提示，结束后按工作人员指引离场。';
BEGIN
IF NOT EXISTS (SELECT 1 FROM rag_schema_version WHERE version=3) THEN
 INSERT INTO rag_models(id,name,kind,base_url,model,credential_env,enabled,fingerprint)
 VALUES(emb,'展厅示例 · 文档向量','EMBEDDING','https://api.siliconflow.cn/v1','BAAI/bge-m3','RAG_CREDENTIAL_SILICONFLOW',true,'preset-embedding-v1');
 INSERT INTO rag_kbs(id,namespace,name,embedding_model_id,chunk_size,chunk_overlap,strategy)
 VALUES(library,'exhibition','体验中心 · 示例资料',emb,900,150,'recursive');
 INSERT INTO rag_documents(id,kb_id,filename,digest,byte_size,pages,metadata)
 VALUES(gen_random_uuid(),library,'体验中心参观指南.txt',encode(sha256(convert_to(sample,'UTF8')),'hex'),octet_length(sample),
 jsonb_build_array(jsonb_build_object('page',1,'text',sample)),'{"category":"展厅示例"}');
 INSERT INTO rag_schema_version(version) VALUES(3);
END IF;
END $preset$;

ALTER TABLE rag_models ADD COLUMN IF NOT EXISTS encrypted_key bytea;
ALTER TABLE rag_models ADD COLUMN IF NOT EXISTS system_prompt text;

CREATE TABLE IF NOT EXISTS exhibit_images (
 id uuid PRIMARY KEY, kind text NOT NULL, name text NOT NULL, mime text NOT NULL, data bytea NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS exhibit_one_map ON exhibit_images(kind) WHERE kind='map';
CREATE TABLE IF NOT EXISTS exhibit_regions (
 entry_id uuid PRIMARY KEY REFERENCES exhibit_entries(id) ON DELETE CASCADE,
 image_id uuid NOT NULL REFERENCES exhibit_images(id), rect jsonb NOT NULL
);
ALTER TABLE exhibit_regions ADD COLUMN IF NOT EXISTS points jsonb;
ALTER TABLE exhibit_entries ADD COLUMN IF NOT EXISTS team text;
ALTER TABLE exhibit_entries ADD COLUMN IF NOT EXISTS audio_status text;
ALTER TABLE exhibit_entries ADD COLUMN IF NOT EXISTS audio_error text;
DO $briefings$
DECLARE first_id uuid;
BEGIN
IF NOT EXISTS (SELECT 1 FROM rag_schema_version WHERE version=101) THEN
 CREATE TABLE exhibit_startup_archive AS SELECT * FROM exhibit_entries WHERE kind='startup';
 SELECT id INTO first_id FROM exhibit_entries WHERE kind='startup' ORDER BY enabled DESC,position,id LIMIT 1;
 UPDATE exhibit_entries SET title='安全文化与体验中心前言',content=(
   SELECT string_agg(content,chr(10) ORDER BY position,id) FROM exhibit_startup_archive
   WHERE enabled OR NOT EXISTS(SELECT 1 FROM exhibit_startup_archive WHERE enabled))
 WHERE id=first_id;
 DELETE FROM exhibit_entries WHERE kind='startup' AND id<>first_id;
 CREATE UNIQUE INDEX exhibit_single_startup ON exhibit_entries(kind) WHERE kind='startup';
 INSERT INTO exhibit_entries(id,kind,team,title,content,position) VALUES
 (gen_random_uuid(),'briefing','仓储物流班','交班先看人车交叉口','各位早上好。今天交班先看收货口。请上一班指出临时堆货和视线受遮挡的位置，步行人员指一指今天使用的人行通道。如果通道被占用，先报告班长，恢复通行条件后再作业。',60),
 (gen_random_uuid(),'briefing','仓储物流班','装卸前确认通道','开工前，请大家看一眼今天的装卸路线。谁负责引导车辆，谁负责提醒行人？请两位同事分别确认。现场指挥不清或者有人进入作业区时，先暂停，等人员退出再继续。',61),
 (gen_random_uuid(),'briefing','设备检修班','检修前对清设备','今天班前会先核对设备。请作业负责人指出工单上的设备编号，再请操作人员在现场复核。设备、作业范围或隔离状态有一项不清楚，就先停下来，请负责人确认后再开始。',62),
 (gen_random_uuid(),'briefing','设备检修班','复工前做好交接','检修收尾时，请大家一起确认工具和人员已经撤离。把尚未恢复的防护设施逐项告诉接班人，由负责人按现场程序确认复工。请接班同事复述今天需要重点关注的一项变化。',63),
 (gen_random_uuid(),'briefing','生产运行班','把本班变化讲清楚','各位同事，今天先说变化。上一班有没有留下异常？现场有没有临时围挡或调整岗位？请交班人指出具体位置，再请接班人复述注意事项。有疑问现在提出，确认清楚后再到岗。',64),
 (gen_random_uuid(),'briefing','生产运行班','认一认本岗位的疏散路线','今天请大家用半分钟找一找岗位附近的疏散图。请一位同事指出当前位置、出口和集合点。发现通道被占用时及时报告；遇到警报，听从现场指挥，按本场所的应急安排撤离。',65);
 UPDATE exhibit_entries SET audio_status='pending' WHERE kind IN ('startup','area','briefing');
 INSERT INTO rag_schema_version(version) VALUES(101);
END IF;
END $briefings$;
CREATE OR REPLACE FUNCTION exhibit_queue_audio() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.kind IN ('startup','area','briefing') THEN
   NEW.audio_status='pending'; NEW.audio_error=NULL; NEW.audio_type=NULL;
 ELSE
   NEW.audio_status=NULL; NEW.audio_error=NULL;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS queue_exhibit_audio ON exhibit_entries;
CREATE TRIGGER queue_exhibit_audio BEFORE INSERT OR UPDATE OF kind,title,content,team,enabled,position ON exhibit_entries
FOR EACH ROW EXECUTE FUNCTION exhibit_queue_audio();
