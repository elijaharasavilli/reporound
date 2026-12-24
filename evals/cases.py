"""Twelve known bugs, each with the same code written correctly. A good checker says "real" for the first one and "false" for the
second one, although the claim is word for word the same. All code here is made for this test."""

CASES = [
    ("No timeout on the web request", "fetch", "A slow server makes the app wait for ever.",
     'def fetch(url):\n    r = requests.get(url)\n    r.raise_for_status()\n    return r.json()\n',
     'def fetch(url):\n    r = requests.get(url, timeout=10)\n    r.raise_for_status()\n    return r.json()\n', "r = requests.get(url"),
    ("SQL injection through the name", "find_user", "The name from the user goes straight into the SQL text.",
     'def find_user(db, name):\n    return db.execute(f"SELECT * FROM users WHERE name = \'{name}\'").fetchone()\n',
     'def find_user(db, name):\n    return db.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()\n', 'return db.execute('),
    ("Two threads can lose an update of the counter", "hit", "The read and the write are not done under a lock.",
     'lock = threading.Lock()\nhits = {}\n\ndef hit(page):\n    n = hits.get(page, 0)\n    hits[page] = n + 1\n',
     'lock = threading.Lock()\nhits = {}\n\ndef hit(page):\n    with lock:\n        n = hits.get(page, 0)\n        hits[page] = n + 1\n', "n = hits.get(page, 0)"),
    ("The error is hidden and nobody can find out", "save", "The exception is swallowed without a log line.",
     'def save(order):\n    try:\n        db.insert(order)\n    except DatabaseError:\n        pass\n',
     'def save(order):\n    try:\n        db.insert(order)\n    except DatabaseError:\n        log.exception("order %s was not saved", order.id)\n        raise\n', "except DatabaseError:"),
    ("The default list is shared between calls", "add_tag", "A mutable default argument keeps old tags.",
     'def add_tag(tag, tags=[]):\n    tags.append(tag)\n    return tags\n',
     'def add_tag(tag, tags=None):\n    tags = list(tags or [])\n    tags.append(tag)\n    return tags\n', "def add_tag(tag, tags="),
    ("The retry never waits", "call_model", "When the service is busy it is called again at once, which makes it worse.",
     'def call_model(prompt):\n    for attempt in range(5):\n        try:\n            return client.ask(prompt)\n        except Busy:\n            continue\n    raise Busy()\n',
     'def call_model(prompt):\n    for attempt in range(5):\n        try:\n            return client.ask(prompt)\n        except Busy:\n            time.sleep(2 ** attempt + random.random())\n    raise Busy()\n', "except Busy:"),
    ("Anyone can delete another person's note", "delete_note", "The owner of the note is not compared with the signed-in user.",
     '@app.delete("/notes/{note_id}")\ndef delete_note(note_id: int, user=Depends(current_user)):\n    note = db.get(note_id)\n    if not note:\n        raise HTTPException(404)\n    db.delete(note)\n',
     '@app.delete("/notes/{note_id}")\ndef delete_note(note_id: int, user=Depends(current_user)):\n    note = db.get(note_id)\n    if not note or note.owner_id != user.id:\n        raise HTTPException(404)\n    db.delete(note)\n', "note = db.get(note_id)"),
    ("A path from the user can leave the folder", "read_file", "../ in the name reads files outside of the uploads folder.",
     'UPLOADS = Path("/srv/uploads")\n\ndef read_file(name):\n    return (UPLOADS / name).read_bytes()\n',
     'UPLOADS = Path("/srv/uploads")\n\ndef read_file(name):\n    p = (UPLOADS / name).resolve()\n    if not p.is_relative_to(UPLOADS):\n        raise PermissionError(name)\n    return p.read_bytes()\n', "(UPLOADS / name)"),
    ("The search shows old results", "search", "A slow answer for an earlier word can replace the newer answer.",
     'let shown = "";\nasync function search(q) {\n  const r = await fetch("/api/search?q=" + encodeURIComponent(q));\n  render(await r.json());\n}\n',
     'let latest = 0;\nasync function search(q) {\n  const mine = ++latest;\n  const r = await fetch("/api/search?q=" + encodeURIComponent(q));\n  const data = await r.json();\n  if (mine !== latest) return;\n  render(data);\n}\n', 'const r = await fetch("/api/search?q="'),
    ("The list of the user is put into the page as HTML", "show", "A name with a script tag would run in the browser.",
     'function show(names) {\n  list.innerHTML = names.map((n) => `<li>${n}</li>`).join("");\n}\n',
     'function show(names) {\n  list.replaceChildren(...names.map((n) => {\n    const li = document.createElement("li");\n    li.textContent = n;\n    return li;\n  }));\n}\n', "names.map((n) =>"),
    ("The cache grows for ever", "remember", "Nothing is ever removed from the dictionary.",
     'cache = {}\n\ndef remember(key, value):\n    cache[key] = value\n    return value\n',
     'cache = OrderedDict()\nLIMIT = 500\n\ndef remember(key, value):\n    cache[key] = value\n    while len(cache) > LIMIT:\n        cache.popitem(last=False)\n    return value\n', "cache[key] = value"),
    ("The average of an empty list breaks", "average", "With no numbers it divides by zero.",
     'def average(scores):\n    return sum(scores) / len(scores)\n',
     'def average(scores):\n    if not scores:\n        return 0.0\n    return sum(scores) / len(scores)\n', "return sum(scores) / len(scores)"),
]


def claims() -> list[dict]:
    """24 claims with the right answer: 12 real bugs and 12 false alarms."""
    out = []
    for i, (title, function, why, bug, good, evidence) in enumerate(CASES):
        ext = "js" if "function " in bug and "def " not in bug else "py"
        for truth, code in (("real", bug), ("false", good)):
            out.append({"id": f"{i + 1:02d}-{truth}", "truth": truth, "code": code,
                        "drawback": {"title": title, "file": f"src/part{i + 1}.{ext}", "function": function, "evidence": evidence,
                                     "severity": "medium", "why": why, "fix": ""}})
    return out
