-- Never infer OAuth ownership from a legacy accounts.anilist_id assertion.
CREATE TABLE web_devices (
  id TEXT PRIMARY KEY, hash TEXT NOT NULL UNIQUE, active INTEGER NOT NULL,
  expires INTEGER NOT NULL, revision TEXT NOT NULL
);
CREATE TABLE web_profiles (
  device TEXT NOT NULL REFERENCES web_devices(id) ON DELETE CASCADE,
  uid INTEGER NOT NULL, username TEXT NOT NULL, avatar TEXT NOT NULL,
  token TEXT NOT NULL, expires INTEGER NOT NULL,
  preferences TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 0,
  linked INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  lease TEXT NOT NULL DEFAULT '', until_at INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(device,uid)
);
CREATE TABLE oauth_states (
  hash TEXT PRIMARY KEY, device_hash TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE INDEX web_expiry ON web_devices(expires);
CREATE INDEX oauth_expiry ON oauth_states(expires);
CREATE INDEX web_link ON web_profiles(linked);
