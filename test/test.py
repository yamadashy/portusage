#!/usr/bin/env python3
"""Checks each row of portusage against servers that this script starts and stops.

    python3 test/test.py PATH_TO_PORTUSAGE

Each server is a copy of this file under some name, so python is the runtime of all of
them. A sandbox keeps portusage from every other server of this computer, so a run disturbs
none of them. Their rows are there and are not looked at.
"""
import os, re, shutil, signal, socket, ssl, subprocess, sys, tempfile, threading, time, unicodedata
from concurrent.futures import ThreadPoolExecutor

HEAD = b"HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"


def html(body, head=HEAD):
    return [head + body]


def status(code, kind, body=b"", more=b""):
    return [b"HTTP/1.1 %s\r\nContent-Type: %s\r\n%s\r\n" % (code, kind, more) + body]


# What a server sends. A number is a pause in seconds.
SAID = {
    "normal": html(b"<html><head><title>Garden plan</title></head></html>"),
    "untitled": html(b"<p>hello</p>"),
    "json": status(b"200 OK", b"application/json", b'{"title":"no"}'),
    "text": status(b"200 OK", b"text/plain", b"<title>no</title>"),
    "missing": status(b"404 Not Found", b"text/html", b"<title>Not this</title>", b"Server: demo/1\r\nX-Powered-By: tea\r\n"),
    "broken": status(b"503 Busy", b"text/plain", b"busy"),
    "unnamed": [b"HTTP/1.0 200 OK\r\n\r\n<title>No type</title>"],
    "bare": [b"HTTP/1.0 200 OK\r\n\r\nhello"],
    "banner": [b"SSH-2.0-test\r\n"],
    "slow": html(b"<title>Slow", HEAD) + [0.6, b" page</title>"],
    "never": [30],
    "half": html(b"<title>Never do") + [30],
    "split": [b"HTT", 0.1, HEAD[3:] + b"<ti", 0.1, b"tle>Two re", 0.1, b"ads</ti", 0.1, b"tle>"],
    "keeps": [b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 13\r\n\r\n<p>hello</p>\n", 30],
    "attributes": html(b"<title data-x='a > b' lang=en>With attributes</title>"),
    "capitals": html(b"<HTML><TITLE>Loud</TITLE>"),
    "lines": html(b"<title>\n   Over\r\n\t several\n lines\n</title>"),
    "entities": html(b"<title>Tom &amp; Ann &lt;3 &quot;x&quot; &#39;y&#x27; &amp;lt; &nope; R&D</title>"),
    "escape": html(b"<title>a\x1b[31mred\x1b[0m \x1b]0;owned\x07b&#27;[2J\xc2\x9b1mc\x00\x08\xe2\x80\xaed</title>"),
    "latin": html(b"<body>\xe9\xe8<title>Caf\xe9 menu</title>"),
    "japanese": html("<title>日本語のとても長い題名がここに入りますので途中で切れるはずですよね</title>".encode()),
    "long": html(b"<title>" + b"word " * 2000 + b"</title>"),
    "late": html(b"<!-- <title>old</title> --><svg><title>icon</title></svg><script>'<title>s</title>'</script>"
                 + b" " * 40000 + b"<title>The real one</title>"),
    "endless": html(b"x" * 300000),
    "empty": html(b"<title> </title>"),
}




def moved(place):
    return status(b"302 Found", b"text/html", b"<title>Not this</title>", b"Location: %s\r\n" % place)


LOGIN = html(b"<title>Please log in</title>")
# What a server sends for each path, PORT being its own number.
PATHS = {
    "hop": {"/": moved(b"/login"), "/login": LOGIN},
    "hops": {"/": moved(b"http://localhost:PORT/a/b"), "/a/b": moved(b"c?x=1#top"), "/a/c?x=1": moved(b"//127.0.0.1:PORT/login"),
             "/login": LOGIN},
    "far": {"/": moved(b"/1"), "/1": moved(b"/2"), "/2": moved(b"/3"), "/3": moved(b"/login"), "/login": LOGIN},
    "elsewhere": {"/": moved(b"https://example.com/")},
    "other port": {"/": moved(b"http://localhost:1/")},
    "to nothing": {"/": moved(b"/gone"), "/gone": SAID["missing"]},
    "to silence": {"/": moved(b"/slow"), "/slow": [30]},
    "injected": {"/": moved(b"/a HTTP/1.0\rX: y")},
    "nowhere": {"/": status(b"302 Found", b"text/html")},
}


def talk(peer, said):
    try:
        for part in said:
            time.sleep(part) if isinstance(part, float | int) else peer.sendall(part)
        peer.shutdown(socket.SHUT_WR)
        peer.recv(1000)
    except OSError:
        pass
    peer.close()


def certificate():
    here = tempfile.mkdtemp()
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
                    "-keyout", here + "/k", "-out", here + "/c"], check=True, capture_output=True)
    made = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    made.load_cert_chain(here + "/c", here + "/k")
    return made


def value_of(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def serve(mode):
    """One process of the test: opens its ports, says which and answers until it is killed."""
    name, _, how = mode.partition("@")
    context = certificate() if name == "tls" else None
    places = {"": ["127.0.0.1"], "six": ["::1"], "all": ["0.0.0.0"], "both": ["127.0.0.1", "::1"],
              "dual": ["::"], "two": ["127.0.0.1"] * 2, "many": ["127.0.0.1"] * 200}[how]
    doors, port = [], int(value_of("--port") or 0)
    for place in places:
        family = socket.AF_INET6 if ":" in place else socket.AF_INET
        door = socket.socket(family)
        door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if place == "::":
            door.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        door.bind((place, port if how in ("", "both") else 0))
        door.listen(16)
        port = door.getsockname()[1]
        doors.append(door)
    print(*sorted({door.getsockname()[1] for door in doors}), flush=True)

    def answer(peer, own):
        if context:
            try:
                context.wrap_socket(peer, server_side=True).close()
            except OSError:
                peer.close()
        elif name == "closes":
            peer.close()
        else:
            asked = b"" if name == "banner" else peer.recv(4000)
            if asked.startswith(b"GET ") and os.environ.get("ASKED"):
                with open(f"{os.environ['ASKED']}/{own}", "ab") as log:
                    log.write(asked.split()[1] + b"\n")
            said = PATHS[name].get(asked.split()[1].decode()) if name in PATHS else SAID[name]
            talk(peer, [part.replace(b"PORT", b"%d" % own) if isinstance(part, bytes) else part for part in said])

    def stand(door):
        while True:
            peer, _ = door.accept()
            threading.Thread(target=answer, args=(peer, door.getsockname()[1]), daemon=True).start()

    for door in doors:
        threading.Thread(target=stand, args=(door,), daemon=True).start()
    calls = [socket.create_connection(("127.0.0.1", int(value_of("--call"))))] if "--call" in sys.argv else []
    signal.pause()
    del calls


started, groups = [], []


def start(mode, folder, script=os.path.abspath(__file__), more=()):
    child = subprocess.Popen([sys.executable, script, "serve", mode, *more], cwd=folder,
                             stdout=subprocess.PIPE, text=True)
    started.append(child)
    return child


def start_below(agent, count, mode, folder, script, *more):
    """Servers below a process that looks like an agent: by its first argument, or by the script that python runs."""
    if os.sep in agent:
        command = [sys.executable, agent, "below", str(count), script, mode, *more]
    else:
        command = [agent, "-c", 'n=$1; shift; while [ $n -gt 0 ]; do "$@" & n=$((n - 1)); done; wait',
                   "-", str(count), sys.executable, script, "serve", mode, *more]
    child = subprocess.Popen(command, executable=sys.executable if os.sep in agent else "/bin/bash", cwd=folder,
                             stdout=subprocess.PIPE, text=True, start_new_session=True)
    groups.append(child.pid)
    return child, [ports_of(child)[0] for _ in range(count)]


def below(count, script, *words):
    for _ in range(int(count)):
        subprocess.Popen([sys.executable, script, "serve", *words])
    signal.pause()


def ports_of(child):
    return [int(word) for word in child.stdout.readline().split()]


def run(program, ports, *words, home, columns=None, before="", behind="", **more):
    """Run it where it can only reach these ports, in a terminal of so many columns or without one."""
    allowed = "".join(f'(allow network-outbound (remote ip "localhost:{port}"))' for port in ports)
    # A sandbox starts no program with the rights of another user unless it lets that one out.
    ps = '(allow process-exec (literal "/bin/ps") (with no-sandbox))'
    rules = f"(version 1)(allow default)(deny network-outbound){allowed}{ps}"
    command = ["sandbox-exec", "-p", rules, program, *map(str, words)]
    around = {name: value for name, value in os.environ.items() if name not in ("HOME", "NO_COLOR")}
    around |= {**({"HOME": home} if home else {}), **more}
    begun = time.time()
    if columns is None:
        done = subprocess.run(command, capture_output=True, start_new_session=True, env=around)
        return done.stdout.decode(), done.returncode, time.time() - begun
    size = f"stty columns {columns} rows 40; {before} \"$@\" {behind}"
    done = subprocess.run(["script", "-q", "/dev/null", "sh", "-c", size, "sh", *command],
                          capture_output=True, stdin=subprocess.DEVNULL, env=around)
    return done.stdout.decode().replace("\r", "").replace("^D\b\b", ""), done.returncode, time.time() - begun


def facts_of(output):
    lines = output.splitlines() or ["?  nothing"]
    return {"what": lines[0].split("  ", 1)[1], **{line[2:15].strip(): line[15:] for line in lines[2:]}}


def sections_of(output):
    """The lines of each section below its rule, and the lines behind the last one."""
    found = {}
    for title, _, body in re.findall(r"^(\S+ [^\n]*:)\n(─+)\n(.*?\n)\n(?=\S|\Z)", output, re.M | re.S):
        found[title] = body
    return found, output.split("\n\n")[-1].splitlines()


def blocks_of(output):
    """The lines of each project behind its title, without ages, with two blanks for every gap."""
    found = {}
    for part in sections_of(output)[0].get(BACKGROUND, "").strip("\n").split("\n\n"):
        title, *lines = part.split("\n")
        lines = [re.sub(r"(?<=\S)   *", "  ", re.sub(r" +\d+[smhd]$", "", line)) for line in lines]
        found[re.sub(r" +\d+[smhd]$", "", title).strip()] = lines
    return found


def pages_of(output):
    """The cells of each page by its port: title, project, age and marks."""
    lines = sections_of(output)[0].get(OPEN, "").splitlines()
    return {int(line.split()[0].rsplit(":", 1)[1]): re.split("  +", line.strip())[1:] for line in lines}


def wide(line):
    return sum(1 + (unicodedata.east_asian_width(c) in "WF") for c in line)


SEQUENCE = re.compile(r"\x1b\[(?:0|1|2|33|34|35|4;34)m|\x1b\]8;;(?:http://localhost:\d+/)?\x1b\\")
OPEN, BACKGROUND, APPS = "🌐 Open in Browser:", "📦 Running in Background:", "💻 Mac and Apps:"
AGE = re.compile(r" *\b\d+s\b")


def main(program):
    wrong = 0

    def check(what, got, wanted):
        nonlocal wrong
        if got != wanted:
            wrong += 1
        print("ok   " if got == wanted else "WRONG", what, repr(got), "" if got == wanted else f"wanted {wanted!r}")

    # The types say that a function may call, start or write something, but not whom or what.
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    source = {name: re.sub(r"//.*", "", open(f"{here}/{name}").read()) for name in os.listdir(here) if name.endswith(".lyr")}
    for word, wanted in {"tcp.connect": ["ask.lyr"], "/ net": [], "run_command": ["run.lyr"], "process.output": ["run.lyr"],
                         "process.run": ["run.lyr"], "program \"": ["run.lyr"], "variable \"": ["run.lyr"],
                         "fs.write": ["memory.lyr", "portusage.lyr"], "\\u{1b}": ["paint.lyr"]}.items():
        check(f"only here: {word}", [name for name in sorted(source) if word in source[name]], wanted)
    check("addresses", re.findall(r'"(127[^"$]*|::1)"', source["ask.lyr"]), ["127.0.0.1", "::1"])
    check("programs", re.findall(r'program "(.*?)"', source["run.lyr"]), ["/usr/sbin/lsof", "/bin/ps", "/bin/stty", "/bin/test"])
    check("variables", re.findall(r'(?<!_)variable "(.*?)"', source["run.lyr"]), ["NO_COLOR", "HOME"])
    check("writes", source["portusage.lyr"].count("fs.write"), 1)

    top = tempfile.mkdtemp(prefix="portusage-")
    for path in ("plain", "shop/.git/worktrees/cart", "shop/deep/er", "cart", "loose/.git", "庭 plan/.git", "asked", "home", "home2", "home3",
                 "farm/.git", "farm/apps/server", "farm/apps/search", "farm/web/src", "farm/tools", "twin/.git", "mixed/.git", "agents/.git", "fleet/.git", "bin"):
        os.makedirs(f"{top}/{path}")
    os.environ["ASKED"] = f"{top}/asked"
    for path, text in {"shop/.git/HEAD": "ref: refs/heads/main\n", "cart/.git": f"gitdir: {top}/shop/.git/worktrees/cart\n",
                       "shop/.git/worktrees/cart/HEAD": "ref: refs/heads/fix/total\n",
                       "loose/.git/HEAD": "0123456789abcdef\n"}.items():
        open(f"{top}/{path}", "w").write(text)
    for name in ("plain/my web server.py", "plain/庭 é.py", "farm/apps/server/server.ts", "farm/apps/search/server.ts", "farm/web/src/index.js",
                 "farm/tools/worker.py", "farm/vite.js", "farm/gallery", "bin/codex", "fleet/worker.py",
                 "agents/one.py", "agents/two.py", "agents/hand.py", "agents/orphan.py"):
        shutil.copy(__file__, f"{top}/{name}")
    pages = {
        "normal": "Garden plan", "untitled": "a page without a title", "json": "no page (JSON)", "text": "no page (plain text)",
        "missing": "no page (404)", "broken": "no page (503)", "banner": "not web", "closes": "not web",
        "tls": "no page (asks for https)", "slow": "Slow page", "never": "no answer", "half": "a page without a title", "split": "Two reads",
        "keeps": "a page without a title", "attributes": "With attributes", "capitals": "Loud", "lines": "Over several lines",
        "entities": "Tom & Ann <3 \"x\" 'y' &lt; &nope; R&D", "escape": "ared bcd", "latin": "Caf\ufffd menu",
        "late": "The real one", "endless": "a page without a title", "empty": "a page without a title",
        "unnamed": "No type", "bare": "no page (no type)",
        "normal@six": "Garden plan", "normal@all": "Garden plan", "normal@dual": "Garden plan", "normal@both": "Garden plan",
        "hop": "Please log in", "hops": "Please log in", "far": "no page (302)", "elsewhere": "a page without a title",
        "other port": "a page without a title", "to nothing": "no page (404)", "to silence": "a page without a title",
        "injected": "a page without a title", "nowhere": "no page (302)",
    }
    folders = {"plain": (None, None), "shop": ("shop", "main"), "shop/deep/er": ("shop", "main"),
               "cart": ("shop/cart", "fix/total"), "loose": ("loose", "no branch, at 01234567"), "庭 plan": ("庭 plan", None)}
    hidden = "s3cretValue"
    own = os.path.basename(__file__)
    scripts = [
        (own, os.path.abspath(__file__), ["--name", "shop"], f"{own} shop"),
        ("--name=", os.path.abspath(__file__), [f"--key={hidden}", "--name=cart", hidden], f"{own} cart"),
        ("no name", os.path.abspath(__file__), ["--token", hidden, "--names", hidden], own),
        ("path with spaces", f"{top}/plain/my web server.py", [hidden, "--name", "a"], "my web server.py a"),
        ("relative path", "my web server.py", [], "my web server.py"),
        ("other letters", f"{top}/plain/庭 é.py", [], "庭 é.py"),
    ]
    home = f"{top}/home"
    kept = f"{home}/Library/Caches/portusage/answers"

    def asked(port):
        return open(f"{top}/asked/{port}").read().split() if os.path.exists(f"{top}/asked/{port}") else []

    def farm(mode, script, *more):
        child = start(mode, f"{top}/farm", script, more)
        return child, ports_of(child)[0]

    try:
        begun = time.time()
        many = start("never@many", f"{top}/shop")
        paged = [(start(mode, f"{top}/shop"), (mode, page)) for mode, page in pages.items()]
        placed = [(start("normal", f"{top}/{folder}"), (folder, *names)) for folder, names in folders.items()]
        named = [(start("normal", f"{top}/plain", script, more), (case, what)) for case, script, more, what in scripts]
        long = start("japanese", f"{top}/cart")
        two = start("normal@two", f"{top}/shop")
        used = [start("never", f"{top}/shop"), start("never@dual", f"{top}/shop")]
        # farm has one row of each sort.
        search, vite, gallery = farm("missing", "apps/search/server.ts"), farm("normal", "vite.js"), farm("elsewhere", "gallery")
        server = farm("broken", "apps/server/server.ts", "--call", str(search[1]))
        index = farm("json@all", "web/src/index.js", "--call", str(vite[1]))
        worker = [farm("never", "tools/worker.py", "--name", "mail"), farm("never@all", "tools/worker.py", "--name=stock"),
                farm("never@two", "tools/worker.py")]
        worker_page = farm("normal", "tools/worker.py", "--name", "ready")
        codex = f"{top}/bin/codex"
        _, [one] = start_below("claude", 1, "normal", f"{top}/agents", "one.py")
        _, [two_by] = start_below(codex, 1, "json@all", f"{top}/agents", "two.py", "--call", str(one))
        hand = ports_of(start("json", f"{top}/agents", "hand.py"))[0]
        gone, [orphan] = start_below("claude", 1, "json", f"{top}/agents", "orphan.py")
        gone.kill()
        gone.wait()
        _, by_claude = start_below("claude", 3, "never", f"{top}/fleet", "worker.py")
        _, by_codex = start_below(codex, 2, "json", f"{top}/fleet", "worker.py")
        by_hand = [ports_of(start("json", f"{top}/fleet", "worker.py"))[0] for _ in range(3)]
        paged, placed, named = [{ports_of(child)[0]: (child.pid, *wanted) for child, wanted in group} for group in (paged, placed, named)]
        long, *used = [ports_of(child)[0] for child in (long, *used)]
        two, many = ports_of(two), ports_of(many)
        mixed = [start("json", f"{top}/mixed")]
        time.sleep(1.1)
        mixed += [start("json", f"{top}/mixed", more=["--call", str(search[1])])]
        time.sleep(2.05 - time.time() % 1)
        pair = [start("json", f"{top}/twin"), start("json", f"{top}/twin")]
        mixed, pair = [[ports_of(child)[0] for child in group] for group in (mixed, pair)]
        farmed = [port for _, port in (search, vite, gallery, server, index, *worker, worker_page)]
        mine = [*paged, *placed, *named, long, *two, *used, *pair, *mixed, *farmed, one, two_by, hand, orphan, *by_claude, *by_codex, *by_hand]
        clients = [socket.create_connection(("127.0.0.1", port)) for port in used]
        # A call whose own end has the number of a port on which somebody else listens.
        six = next(port for port in paged if paged[port][1] == "normal@six")
        clients.append(socket.create_connection(("127.0.0.1", used[0]), source_address=("127.0.0.1", six)))
        by_mode = {mode: port for port, (_, mode, _) in paged.items()}

        output, status, took = run(program, mine, home=home)
        check("status", status, 0)
        check("within 3 seconds", took < 3, True)
        print(f"     {took:.2f} s")
        blocks, pages_in, (parts, last) = blocks_of(output), pages_of(output), sections_of(output)
        check("sections", list(parts), [OPEN, BACKGROUND, APPS])
        check("a rule as wide as its title", [wide(rule) for rule in re.findall("^─+$", output, re.M)], [wide(title) for title in parts])
        no_age = lambda cells: [cell for cell in cells if not re.fullmatch(r"\d+s", cell)]
        check("pages of a project", [no_age(pages_in[port]) for port in (vite[1], worker_page[1], gallery[1])], [["Garden plan", "farm"], ["Garden plan", "farm"], ["gallery", "farm"]])
        check("with their age", [len(cells) - len(no_age(cells)) for cells in pages_in.values()], [1] * len(pages_in))
        others = sorted([(search[1], "", f"search  server.ts  ← mixed {own[:-3]}, server"), (server[1], "", "server  server.ts"), (index[1], " LAN", "web  index.js")])
        got = blocks["farm"]
        check("the other ports", got[:3], [f"    {port}{lan}  {rest}" for port, lan, rest in others])
        extra = sorted(int(port) for port in re.findall(r"\d{4,5}", got[3]))
        entries = {"mail": [worker[0][1]], "stock": [worker[1][1]], "worker": [port for port in extra if port not in (worker[0][1], worker[1][1])]}
        plain_fold = re.sub(r" \d+s\b", "", got[3])
        check("folded", (len(got), len(entries["worker"]), sorted(plain_fold.strip().split("  ")[1:]), plain_fold.split()[0]),
              (4, 2, sorted([f"mail {worker[0][1]}", f"stock {worker[1][1]} LAN", "worker {}, {}".format(*entries["worker"])]), "worker.py"))
        check("one age in the title", [re.search(rf"^  {name}  \d+s$", output, re.M) is not None for name in ("twin", "mixed")], [True, False])
        check("or one in each row", [len(re.findall(rf"^    {port} .*  \d+s$", output, re.M)) for port in (*pair, *mixed)], [0, 0, 1, 1])
        order = [title for title in blocks if title in ("twin", "mixed", "farm")]
        check("newest first", order, ["twin", "mixed", "farm"])
        found = list(dict.fromkeys(cells[1] for cells in pages_in.values() if cells[1] in blocks))
        check("pages in the same order", found, [title for title in blocks if title in found])
        check("a project with nothing but pages", [name in blocks for name in ("loose", "shop/cart", "庭 plan")], [False] * 3)
        rows = {int(row[1]) for row in re.finditer(r"^    (\d+) .*$", output, re.M)}
        flat = {int(port) for port in re.findall(r"\b\d{4,5}\b", output)}
        check("no port is missing", [port for port in mine if port not in flat], [])
        check("no port is there twice", [port for port in mine if len(re.findall(rf"\b{port}\b", output)) != 1], [])
        label = lambda title: title if len(title) <= 40 else title[:39].rstrip()
        for port, (_, mode, page) in paged.items():
            is_page = "(" not in page and page[:2] != "no"
            title = page if page != "a page without a title" else own[:-3]
            check(mode + " in the overview", (port in pages_in, pages_in.get(port, [""])[0].startswith(label(title))), (is_page, is_page))
            marked = "LAN" in pages_in[port] if is_page else bool(re.search(rf"\b{port} +LAN", output))
            check(mode + " is open", marked, mode[-4:] in ("@all", "dual"))
        words_out = [word for word in ("404", "503", "302", "JSON", "not web", "no answer", "unknown", "other device") if re.search(rf"\b{word}\b(?! *\d)", re.sub(r"\d{5}", "", "\n".join(blocks["farm"] + blocks["shop"])))]
        check("nothing about the ports without a page", words_out, [])
        check("japanese title is cut", (pages_in[long][0][-1], wide(pages_in[long][0]) <= 40), ("…", True))
        check("a user that does not listen", all(f"← {own[:-3]}" in output or port not in rows for port in used), True)
        check("last line", output.splitlines()[-1], "LAN open to other devices    by Claude/Codex started by that agent")
        got = [re.sub(r" \d+s\b", "", line) for line in blocks["agents"]]
        check("a page of an agent", no_age(pages_in[one]), ["Garden plan", "agents", "by Claude"])
        check("agents", got, [line for _, line in sorted([(two_by, f"    {two_by} LAN  two  two.py  by Codex"), (hand, f"    {hand}  hand  hand.py"), (orphan, f"    {orphan}  orphan  orphan.py")])])
        got = [re.sub(r" \d+s\b", "", line) for line in blocks["fleet"]]
        fold = lambda ports: f"    worker.py  worker {', '.join(map(str, sorted(ports)))}"
        check("a line for each mark", got, [*[f"    {port}  worker  worker.py  by Codex" for port in sorted(by_codex)],
                                            *[line for _, line in sorted([(min(by_claude), fold(by_claude) + "  by Claude"), (min(by_hand), fold(by_hand))])]])
        check("no mark at the apps", re.findall("by (?:Claude|Codex)$", parts[APPS], re.M), [])

        text = open(kept).read()
        check("only the user can read it", [oct(os.stat(path).st_mode & 0o777) for path in (kept, os.path.dirname(kept))], ["0o600", "0o700"])
        check("nothing else is left there", os.listdir(os.path.dirname(kept)), ["answers"])
        lines = {int(line.split("\t")[0]): line.split("\t") for line in text.splitlines()}
        check("a line of the memory", lines[vite[1]][1:2] + lines[vite[1]][3:], [str(vite[0].pid), "page", "Garden plan"])
        check("young ones without a page are not kept", [port for port in (search[1], server[1], used[0]) if port in lines], [])

        # A terminal and a pipe say the same, and a page is asked once.
        with ThreadPoolExecutor(6) as pool:
            jobs = [pool.submit(run, program, mine, home=home, columns=columns) for columns in (60, 80, 100, 140)]
            jobs += [pool.submit(run, program, mine, home=home, columns=100, NO_COLOR="1"),
                     pool.submit(run, program, mine, home=home, columns=100, behind="| cat"),
                     pool.submit(run, program, mine, home=home, columns=100, NO_COLOR="")]
            shown = [job.result()[0] for job in jobs]
        check("a page is asked once", [asked(vite[1]), asked(by_mode["hop"])], [["/"], ["/", "/login"]])
        check("one without a page while it is young", len(asked(search[1])), 8)
        for columns, seen in zip((60, 80, 100, 140), shown):
            bare = SEQUENCE.sub("", seen)
            check(f"{columns} columns cut no address", [port for port in pages_in if not re.search(rf"^  http://localhost:{port}( |$)", bare, re.M)], [])
            check(f"{columns} columns", (max(map(wide, bare.splitlines())) <= min(columns, 100), "\x1b" in bare, "server.ts" in bare, "← " in bare),
                  (True, False, True, True))
        same = AGE.sub("", output)
        check("the same in a terminal", AGE.sub("", SEQUENCE.sub("", shown[2])) == same, True)
        check("plain", [("\x1b" in text, AGE.sub("", text) == same) for text in shown[4:6]], [(False, True)] * 2)
        check("the title of the other programs", [output.splitlines().count(APPS), shown[2].count(f"\n\x1b[1m{APPS}\x1b[0m\n\x1b[2m{'─' * wide(APPS)}\x1b[0m\n")], [1, 1])
        check("an empty NO_COLOR", "\x1b" in shown[6], True)
        check("link", f"\x1b]8;;http://localhost:{vite[1]}/\x1b\\\x1b[4;34mhttp://localhost:{vite[1]}\x1b[0m\x1b]8;;\x1b\\" in shown[2], True)
        check("links lead to pages", {int(port) for port in re.findall(r"localhost:(\d+)/", shown[2])} & set(mine) == set(pages_in) & set(mine), True)

        # A terminal without a size says 0.
        for columns in (0, 5, 39):
            narrow, status, _ = run(program, mine, home=home, columns=columns)
            bare = SEQUENCE.sub("", narrow)
            check(f"{columns} columns count as unknown", (status, "oom" in narrow, [line for line in bare.splitlines() if line.startswith("LAN open")], max(map(wide, bare.splitlines())) <= 100),
                  (0, False, [output.splitlines()[-1]], True))
        bare = SEQUENCE.sub("", run(program, mine, home=home, columns=40)[0])
        check("40 columns are not", max(map(wide, bare.splitlines())) <= 40, True)
        check("nor do they cut an address", [port for port in pages_in if not re.search(rf"^  http://localhost:{port}$", bare, re.M)], [])

        # One port in detail asks again.
        with ThreadPoolExecutor(6) as pool:
            views = dict(zip(mine, pool.map(lambda port: run(program, mine, port, home=home)[0], mine)))
        facts = {port: facts_of(view) for port, view in views.items()}
        check("detail asks again", len(asked(vite[1])), 2)
        check("three hops", asked(by_mode["far"])[-4:], ["/", "/1", "/2", "/3"])
        check("a target with a line break", set(asked(by_mode["injected"])), {"/"})
        for port, (pid, mode, page) in paged.items():
            check(mode, (facts[port]["page"], facts[port]["what"], facts[port]["project"], facts[port]["pid"]), (page, own, "shop", str(pid)))
            check(mode + " scope", facts[port]["scope"], "network" if mode[-4:] in ("@all", "dual") else "this Mac")
        for port, (_, folder, project, branch) in placed.items():
            check(folder, (facts[port].get("project"), facts[port].get("branch")), (project, branch))
            check(folder + " title", pages_in[port][1], project or "no project")
        for port, (_, case, what) in named.items():
            check(case, facts[port]["what"], what)
        check("one row for two addresses", facts[by_mode["normal@both"]]["listens at"].count(","), 1)
        check("two ports of one process", [facts[port].get("also has") for port in two], [str(two[1]), str(two[0])])
        check("started together", [facts[port].get("started with") for port in pair], [str(pair[1]), str(pair[0])])
        check("connected", [facts[port]["used by"] for port in used], [own, own])
        check("server", facts[by_mode["missing"]]["server"], "demo/1, tea")
        check("started by", facts[two[0]]["started by"].split(", ")[0], own)
        everything = "".join([output, *shown, *views.values()])
        check("no secret", [hidden in everything, hidden in open(kept).read()], [False, False])
        check("no path of a folder", [word for word in (top, os.path.expanduser("~")) if word in everything + open(kept).read()], [])
        check("no control characters", re.findall(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202e]", SEQUENCE.sub("", everything)), [])
        check("nobody listens", run(program, mine, 1, home=home)[:2], ("", 1))
        check("a wrong word", run(program, mine, "65536", home=home)[1], 2)

        # What happens to the memory.
        vite[0].kill()
        vite[0].wait()
        again = farm("normal", "vite.js", "--port", str(vite[1]))
        output, _, _ = run(program, mine, home=home)
        lines = {int(line.split("\t")[0]): line.split("\t") for line in open(kept)}
        check("a restarted server is asked again", (again[1] == vite[1], len(asked(vite[1]))), (True, 3))
        check("the old process is forgotten", [line.split("\t")[1] for line in open(kept) if line.startswith(f"{vite[1]}\t")], [str(again[0].pid)])
        whole = open(kept).read()
        same = AGE.sub("", output)

        def like(text):
            """Whether a run says the same. Other servers of this computer come and go, so only groups with one of these ports count."""
            groups = [[part.strip("\n") for part in AGE.sub("", one).split("\n\n") if set(map(int, re.findall(r"\d{4,5}", part))) & set(mine)] for one in (text, same)]
            for one, other in zip(*groups):
                if one != other:
                    print("     differs", [pair for pair in zip(one.split("\n"), other.split("\n")) if pair[0] != pair[1]][:4])
            return groups[0] == groups[1]

        # The others are kept as soon as they are 30 seconds old, which can happen meanwhile.
        kept_pages = lambda lines: {line for line in lines if "\tpage\t" in line}
        planted = whole.replace("page\tGarden plan", "page\tGarden \x1b]0;x\x07plan")
        for case, data in {"broken": b"\xff\xfe\x00\t\t\n\n9\t9", "cut in an outcome": whole[:whole.rindex("\tpage\t") + 3].encode(),
                           "cut in a title": whole[:whole.rindex("Garden plan") + 3].encode(), "without a title": whole.replace("page\tGarden", "page Garden").encode(),
                           "extra columns and unknown lines": ("last\tThu Dec 31 21:38:05 2026\nnonsense\n\n" + whole.replace("\n", "\tGarden plan\tmore\n") + "x\ty\tz\tpage\tno\n").encode(),
                           "planted": planted.encode()}.items():
            open(kept, "wb").write(data)
            check(f"{case} memory", (like(run(program, mine, home=home)[0]), kept_pages(open(kept)) == kept_pages(whole.splitlines(True))), (True, True))
        open(kept + ".new", "w").write("left over")
        os.remove(kept)
        check("a file left over", [like(run(program, mine, home=home)[0]) for _ in range(2)] + os.listdir(os.path.dirname(kept)), [True, True, "answers"])
        os.remove(kept)
        os.chmod(os.path.dirname(kept), 0o500)
        open(f"{top}/file", "w").close()
        os.chmod(f"{top}/home3", 0o500)
        for case, place in {"unwritable folder": home, "a file as home": f"{top}/file", "no home": None, "unwritable home": f"{top}/home3"}.items():
            done = run(program, mine, home=place)
            check(case, (like(done[0]), done[1]), (True, 0))
        os.chmod(os.path.dirname(kept), 0o700)
        os.mkdir(kept)
        check("a folder in its place", like(run(program, mine, home=home)[0]), True)
        os.rmdir(kept)

        output, _, took = run(program, [*mine, *many], home=f"{top}/home2")
        shown = {int(port) for port in re.findall(r"\b\d{4,5}\b", output)}
        check("200 more silent ports", (len(many), set(many) <= shown, took < 4), (200, True, True))
        print(f"     {took:.2f} s")

        time.sleep(max(0, begun + 34 - time.time()))
        run(program, mine, home=home)
        before = len(asked(search[1])), len(asked(server[1]))
        run(program, mine, home=home)
        check("one without a page is kept from 30 seconds on", (len(asked(search[1])), len(asked(server[1]))), before)
        check("with its answer", [line.split("\t")[3] for line in open(kept) if int(line.split("\t")[0]) == search[1]], ["no page (404)"])
        check("no secret in the memory", hidden in open(kept).read(), False)
    finally:
        for group in groups:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for child in started:
            child.kill()
            child.wait()
        subprocess.run(["chmod", "-R", "u+w", top])
        shutil.rmtree(top)
    print("all as expected" if wrong == 0 else f"{wrong} wrong")
    return wrong != 0


def alone(program):
    """Run the test as a child of launchd. An agent may have started it, and then each server here would have its mark."""
    reader, writer = os.pipe()
    if os.fork() == 0:
        if os.fork() == 0:
            while os.getppid() != 1:
                time.sleep(0.01)
            failed = 1
            try:
                failed = main(program)
            finally:
                sys.stdout.flush()
                os.write(writer, b"%d" % failed)
        os._exit(0)
    os.close(writer)
    return os.read(reader, 1) != b"0"


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2])
    elif sys.argv[1] == "below":
        below(*sys.argv[2:])
    else:
        sys.exit(alone(os.path.abspath(sys.argv[1])))
