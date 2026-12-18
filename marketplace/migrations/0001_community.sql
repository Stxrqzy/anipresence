CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    login TEXT COLLATE NOCASE UNIQUE,
    banned INTEGER NOT NULL DEFAULT 0 CHECK (banned IN (0, 1))
);

CREATE TABLE challenges (
    token_hash TEXT PRIMARY KEY,
    login TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires INTEGER NOT NULL
);
CREATE INDEX challenges_expiry ON challenges(expires);

CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires INTEGER NOT NULL
);
CREATE INDEX sessions_expiry ON sessions(expires);
CREATE INDEX user_sessions ON sessions(user_id);

CREATE TABLE limits (
    bucket TEXT PRIMARY KEY,
    hits INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE INDEX limits_expiry ON limits(expires);

CREATE TABLE reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body TEXT NOT NULL CHECK (length(body) <= 1500),
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    UNIQUE (author, kind, item_id)
);
CREATE INDEX item_reviews ON reviews(kind, item_id, hidden, created_at DESC);
CREATE INDEX profile_reviews ON reviews(author, hidden, created_at DESC);

CREATE TABLE votes (
    review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    voter INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (review_id, voter)
);
CREATE TRIGGER reset_votes AFTER UPDATE OF rating, body ON reviews
WHEN NEW.rating <> OLD.rating OR NEW.body <> OLD.body
BEGIN
    DELETE FROM votes WHERE review_id = NEW.id;
END;

CREATE TABLE reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    reporter INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
    created_at INTEGER NOT NULL,
    resolved_at INTEGER,
    UNIQUE (review_id, reporter)
);
CREATE INDEX open_reports ON reports(resolved_at, id);

CREATE TABLE moderation_log (
    id INTEGER PRIMARY KEY,
    moderator INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

-- Only short-lived, keyed per-event fingerprints. Long-term totals contain
-- no user, address, version or fingerprint.
CREATE TABLE receipts (
    fingerprint TEXT PRIMARY KEY,
    item TEXT NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('download', 'install')),
    day INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE INDEX receipt_expiry ON receipts(expires);
CREATE TABLE activity (
    item TEXT NOT NULL,
    day INTEGER NOT NULL,
    downloads INTEGER NOT NULL,
    installs INTEGER NOT NULL,
    PRIMARY KEY (item, day)
);
CREATE TRIGGER count_receipt AFTER INSERT ON receipts
BEGIN
    INSERT INTO activity(item, day, downloads, installs)
    VALUES (NEW.item, NEW.day, NEW.event = 'download', NEW.event = 'install')
    ON CONFLICT(item, day) DO UPDATE SET
        downloads = downloads + excluded.downloads,
        installs = installs + excluded.installs;
END;
