-- One explicitly shared, encrypted position per account. The revision survives
-- clearing so an old browser cannot resurrect a deleted handoff.
ALTER TABLE accounts ADD COLUMN resume_cipher TEXT NOT NULL DEFAULT '';
ALTER TABLE accounts ADD COLUMN resume_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE accounts ADD COLUMN resume_until INTEGER NOT NULL DEFAULT 0;
