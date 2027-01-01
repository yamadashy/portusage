# portusage

Shows what runs on each listening TCP port of your Mac: the pages that you can open, the other ports of your projects, and the rest.

```text
$ portusage

🌐 Open in Browser:
───────────────────
  http://localhost:3000   Cart - Shop   shop/fix-cart  18m
  http://localhost:8090   Music Box     LAN

📦 Running in Background:
─────────────────────────
  shop/fix-cart  18m
    3001  LAN  api          server.ts  ← Cart - Shop
    3002       search       server.ts  by Claude

  shop  3d
    worker.ts  mail 4710  print 4711  stock 4712 LAN   by Codex

💻 Mac and Apps:
────────────────
  Notes 6001   Music Box 8091

LAN open to other devices    by Claude/Codex started by that agent
```

- **Open in Browser** has every port with a page. In a terminal, the address is a link.
- **Running in Background** has the other ports of your projects.
- **Mac and Apps** has the ports of all other programs.
- **LAN** accepts connections from other devices, unless a firewall blocks them.
- **by Claude** / **by Codex**: started by Claude Code or Codex. The mark is missing if the program that started the server has ended.
- **←** shows what is connected right now. For a page, `portusage 3000` says it.

## Requirements

A Mac with Apple silicon. It has not been tried on anything else.

## Install

portusage is written in [Lyren](https://github.com/lyren-lang/lyren) and has to be built from source. You need Git and the Xcode Command Line Tools.

Build the Lyren compiler at the commit that portusage was tried with:

```sh
git clone https://github.com/lyren-lang/lyren.git
cd lyren
git checkout 43bdbd164c1f1cbb40c4090a3e1d05af5b9a55a38920190314119a36ed574867
./x boot
lyr=$(cat .work/boot-path)
cd ..
```

Then, in the same shell, build portusage:

```sh
git clone https://github.com/yamadashy/portusage.git
cd portusage
"$lyr" build src/portusage.lyr --out .work/portusage
```

Copy `.work/portusage` to a folder in your `PATH`.

## Usage

```sh
portusage          # all ports, by project
portusage 3000     # all that is known about one port
portusage --help
```

Set `NO_COLOR` to turn off colors.

## What it does on the network

To find the titles, portusage sends each server a request for its page. **This can wake a server that starts on demand.** It calls only your own Mac, at `127.0.0.1` or `::1`.

Each server is asked once, and the answer is remembered in `~/Library/Caches/portusage/answers` until its process ends. A server without a page is asked again until it has run for 30 seconds. `portusage 3000` always asks again.

## Test

With Python 3.10 or later:

```sh
python3 test/test.py .work/portusage
```

The test starts its own servers and contacts no others.

## License

[MIT](LICENSE)
