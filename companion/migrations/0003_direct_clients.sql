-- Client-direct AniList transport: a vault is scoped to the actual credential,
-- never to a username or user ID asserted by an unauthenticated client.
ALTER TABLE accounts ADD COLUMN credential_hash TEXT;
ALTER TABLE accounts ADD COLUMN anilist_id INTEGER;
UPDATE accounts SET anilist_id=id;
CREATE UNIQUE INDEX accounts_credential ON accounts(credential_hash);
