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
git checkout 4c0084209669498a24f3b771354b2ebb0b6150af1c0a643f075f87557af56fe7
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
portusage --help
```

Set `NO_COLOR` to turn off colors.

## What it does on the network

To find the titles, Portusage sends each server a request for its page. **This can wake a server that starts on demand.** It calls only your own Mac, at `127.0.0.1` or `::1`.

Each server is asked once, and the answer is remembered in `~/Library/Caches/portusage/answers` until its process ends. A server without a page is asked again until it has run for 30 seconds. `portusage 3000` always asks again.

## What the types guarantee

In Lyren, the type of a function names all that it may do, such as calling a port or writing a file, and the build checks that. So this holds for every run:

- The code that reads titles, lays out the table or chooses which servers to ask cannot call one itself. Only the code that gets the right to do so can.
- The code that reads command lines can find out whether a file is there, but it cannot open one.
- The command line of a program, which can hold a password, can be read in one source file alone. Out of it come only the name of the program or its app, the script or module that it runs, and the word behind `--name`.
- No page can keep the code that reads it busy forever. Each of its loops is proved to end, though not how soon. A talk with a server has no such proof, but a limit of 0.8 seconds.
- No more than three redirects are followed.
- A column of the table is never computed from a subtraction that goes below zero.

For the first, the third, the fourth and the last of these, a file `src/reject*.lyr` breaks the rule on purpose, and the test checks that it does not build.

The types do not say everything:

- They say that a function may call, start or write something, but not whom or what. That only your own Mac is called, that only `lsof`, `ps`, `stty` and `test` are started, and that a single source file writes to the disk, is checked by a test that reads the source.
- Within that one source file, nothing but care keeps a password from going along with the rest. Tests look for one in the output and in the remembered answers.
- They do not say that a title, a name or an age is right. Only tests do.
- A mistake in the compiler, which is young, would break all of this.

## Test

In the shell that has built Portusage:

```sh
"$lyr" run test/run.lyr -- "$lyr"
```

This builds Portusage and its tests and runs them, which takes half a minute. The tests are written in Lyren too. They start their own servers and contact no others.

## License

[MIT](LICENSE)
