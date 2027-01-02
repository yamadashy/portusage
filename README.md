<h1 align="center">Portusage</h1>

<p align="center">
  <b>See what runs on each port of your Mac</b>
</p>

<p align="center">
  <img src="assets/portusage.png" alt="Output of Portusage in a terminal, in three sections: Open in Browser with the address of each page, Running in Background with the other ports of each project, and Mac and Apps" width="700">
</p>

- **Open in Browser** has every port with a page. In a terminal, the address is a link.
- **Running in Background** has the other ports of your projects.
- **Mac and Apps** has the ports of all other programs.
- **LAN** accepts connections from other devices, unless a firewall blocks them.
- **by Claude** / **by Codex**: started by Claude Code or Codex. The mark is missing if the program that started the server has ended.
- **←** shows what is connected right now. For a page, `portusage 3000` says it.

## Requirements

A Mac with Apple silicon. It has not been tried on anything else.

## Install

Portusage is written in [Lyren](https://github.com/lyren-lang/lyren) and has to be built from source. You need Git and the Xcode Command Line Tools.

Build the Lyren compiler at the commit that Portusage was tried with:

```sh
git clone https://github.com/lyren-lang/lyren.git
cd lyren
git checkout 0881c076c1855a13fe444366a1892a2eed99cb70ce0f748e1a1ff7e3cfddac81
./x boot
lyr=$(cat .work/boot-path)
cd ..
```

Then, in the same shell, build Portusage:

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
portusage watch    # each server that starts or ends from now on
portusage wait     # the address of this project's server, once it has a page
portusage --help
```

In a terminal, the page of one port has a QR code that opens it on a phone in the same network, if other devices can reach the server. If Tailscale is connected, the page also has the address there, even for a server that only `tailscale serve` publishes, and the code is for that one.

`portusage watch` runs until Ctrl-C and prints one line for each change:

```
14:02  + 3001  shop/fix-cart  by Codex
14:08  - 3001  shop/fix-cart
14:09  + 3001  docs           by Claude
14:09  + 3002  shop/fix-cart  was 3001
```

It looks every two seconds. A server that is back at its port within some five seconds gets no line, and neither do the ports of Mac apps without a page. `was 3001` means that the same script had that port before.

`portusage wait` is for a script or an agent that has just started a server and does not know its port:

```
~/shop/fix-cart $ portusage wait
http://localhost:3001
```

It waits until a server of the project in this folder has a page, and prints only the address. If there are several, it takes the one that started last. `portusage wait 3000` waits for that port, where any answer over HTTP will do. After 60 seconds it gives up with status 1.

Set `NO_COLOR` to turn off colors, and with them the code.

## What it does on the network

To find the titles, Portusage sends each server a request for its page. **This can wake a server that starts on demand.** It calls only your own Mac, at `127.0.0.1` or `::1`.

Each server is asked once, and the answer is remembered in `~/Library/Caches/portusage/answers` until its process ends. A server without a page is asked again until it has run for 30 seconds. `portusage 3000` always asks again.

## What the types guarantee

In Lyren, the type of a function names all that it may do, such as calling a port or writing a file. So the build makes sure that:

- the code that reads titles, lays out the table or chooses which servers to ask cannot call one itself,
- the command line of another program, which can hold a password, can be read in one source file alone,
- no page can keep the code that reads it busy forever, since each of its loops is proved to end,
- a redirect cannot lead to another computer or another port, and no more than three are followed,
- every title, name and path has lost what a terminal would obey before it is shown or remembered,
- `portusage watch` can print nothing but lines made of such words,
- the remembered answers are only replaced by a complete file, and only by the run that wrote it,
- no port is 0 or above 65535, whatever `lsof` or the remembered file says.

The files `src/reject*.lyr` break such rules on purpose, and the test checks that they do not build.

The types do not say that a title or a name is right, or that the two addresses in `src/wire.lyr` are those of this Mac. And a text that a guard has found to be short could still go through `label.own`, the door for fixed words. Tests check these.

## Test

In the shell that has built Portusage:

```sh
"$lyr" run test/run.lyr -- "$lyr"
```

This builds Portusage and its tests and runs them, which takes half a minute. The tests are written in Lyren too. They start their own servers and contact no others.

## License

[MIT](LICENSE)
