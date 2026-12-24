-- Run after a verified backup, with the API stopped. No re-embedding.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
LOCK TABLE fm_para IN ACCESS EXCLUSIVE MODE;
DO $migration$
DECLARE
    expected text;
    actual text;
BEGIN
    IF EXISTS (SELECT FROM fm_job WHERE status IN ('running','queued','pausing')) THEN
        RAISE EXCEPTION 'Active jobs';
    END IF;
    IF EXISTS (SELECT FROM pg_attribute WHERE attrelid='fm_para'::regclass
               AND attname='embedding' AND atttypid='vector'::regtype) THEN
        SELECT md5(string_agg(md5(concat_ws('|', id, chapter, pos, size, md5(body),
            coalesce(md5(halfvec_send(embedding::halfvec(1024))), '-'))), '' ORDER BY id))
            INTO expected FROM fm_para;
        ALTER TABLE fm_para ALTER COLUMN embedding TYPE halfvec(1024)
            USING embedding::halfvec(1024);
        SELECT md5(string_agg(md5(concat_ws('|', id, chapter, pos, size, md5(body),
            coalesce(md5(halfvec_send(embedding)), '-'))), '' ORDER BY id))
            INTO actual FROM fm_para;
        IF expected IS DISTINCT FROM actual THEN
            RAISE EXCEPTION 'Paragraph or vector mismatch';
        END IF;
        INSERT INTO fm_vector_epoch(book) SELECT DISTINCT book FROM fm_chapter
            ON CONFLICT(book) DO UPDATE SET revision=excluded.revision;
    END IF;
END
$migration$;
COMMIT;
ANALYZE fm_para;
