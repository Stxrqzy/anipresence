"""Pins for the 4.0.0 compiled descriptors. Never used to authorize execution."""
import json
import time

PINS = {
    "2fe38af5f25118d8ed4e9727b7c9769052ee7dfa2df3aa8157fe2ef43b09f78f",  # official-crunchyroll
    "cdd68c709182ed1a997e22cbb905c09eed40a4c99bd2c7bf19e2fa86d5c9cbde",  # official-hidive
    "e05bd10b51ba1d2d4f34eec917d4604fd7eaa0860b6e3cbb285669636f10f65e",  # official-netflix
    "0b664cdc042ca35f2b98c3f72935f9b6102253b636950e3f9e073f6d149337b5",  # official-hulu
    "a5ea0bce6cbdd007544c7d1670ea5bd071f832531d6fdc9dc9e6a17864139248",  # official-gogoanime
    "f526958034a2d78b6d16cf3f3985661312406a48612162032ed42187fab953bd",  # official-aniwave
    "45c697b5b68bada04ab2033c4fdc0757b5401ad1796c9f1ddc282ff5fd45a4e4",  # official-hianime
    "ce430aabfb81f879291919beadb6fca320e9a5138f3ec861a7b0e1cdd375c811",  # official-animepahe
    "183c4719cffc50338d52cbdebfb26599eada9273a39b88b3fceb03b8b13527aa",  # official-miruro
    "aa964c1b472b470bb40244f8fd271e34be73ed5093f903e84c25f8ee95a14108",  # official-anipm
    "6ede0f608ab5bd1f05c5bead43fb2c9d685ae9d535cd50f554760c3a091c377c",  # official-bilibili
    "80a49cb109749b316b55c5546d48b285685d751e06d7302c0a2ae675a970c890",  # official-prime-video
    "3c6763394b76576800c0428959d44a6f8783503f4472368b2c02ae3f0825e8d5",  # official-disney-plus
    "fc11b8464aeeb08cbb02f3ed827eb6425795238d6e1fcb49dabf1cf086729c2c",  # official-wcofun
    "4950086a90c7dea119f208d2f6523f4763fc7ff53edb5819bb348d2cf9195163",  # official-watchcartoononline
    "b9c59e016713d8ee5d125dd990617ca8f3f2dad9e3f032e32a6a24a904e282d0",  # official-kissanime
    "82e89e38dd8e06af99c0256ae46f264d1872840230a6f388e1da7bfd065bfe97",  # official-animetwist
    "eb35073613a9a6db63aaf25b1e43cb1908f5d2c1fe0ff01e8731335086cac62b",  # official-animedao
    "a0ff78927ac95686671689d7834ff41bb79083b23996db4751de115de1fb0588",  # official-animekisa
    "899276e868015af273f49b61e15acf68007f11842fc8d76d5dbf87979bbcd222",  # official-kickassanime
    "e61b3c9e11ce0f34f6b07db7ecf3797142e8a8d0885e83b5b7f9e8e0135e695c",  # official-custom-sites
}


def historical(package):
    from ..integrations import digest
    if isinstance(package, dict) and package.get("id") == "official-custom-sites":
        if digest(package) == "1d88bd8d70825b7e189262bf1e165d9e1d496819b745b76502d528e75735f163":
            return True  # Retired 4.0.1–4.1.x custom-site descriptor.
    if isinstance(package, dict) and package.get("id") == "official-netflix":
        if digest(package) == "0c43058ad0befed56557e786bb2ca61aba3671702b813bc42c1f652d6d9a83d1":
            return True  # Exact bundled 4.0.1/4.0.2 descriptor only.
    return (isinstance(package, dict) and package.get("kind") == "trusted-adapter"
            and package.get("version") == "1.0.0" and digest(package) in PINS)


def migrate(db, store):
    """Inside preinstall's transaction; replayable for restored profiles."""
    from ...browser.official import packages
    rows = db.execute("""SELECT identity,body FROM documents WHERE owner=?
        AND collection='integrations' AND identity LIKE 'official-%'""", (store.owner,)).fetchall()
    for row in rows:
        body = json.loads(row["body"])
        if not isinstance(body, dict) or body.get("origin"):
            continue
        old = body.get("package")
        if not isinstance(old, dict) or not historical(old) or old["id"] != row["identity"]:
            continue
        replacement = packages().get(row["identity"])
        if replacement is None:
            if row["identity"] == "official-custom-sites":
                db.execute("INSERT OR IGNORE INTO documents VALUES(?,'legacy_sites','adapter',1,?,?)",
                           (store.owner, time.time(), row["body"]))
            db.execute("DELETE FROM documents WHERE owner=? AND collection='integrations' AND identity=?",
                       (store.owner, row["identity"]))
        elif replacement != old:
            body["package"] = replacement
            db.execute("""UPDATE documents SET body=?,updated=?,revision=revision+1
                WHERE owner=? AND collection='integrations' AND identity=?""",
                       (store._encode(body), time.time(), store.owner, row["identity"]))
