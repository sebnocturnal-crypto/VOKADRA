# Security and trust

VOKADRA is a programming language for beginners. This file says, plainly, what a
VOKADRA program can and cannot do, so you know what trust you are placing in a
program before you run it.

## Running a program

**Only run programs you trust, as you would a script in any language.** A program
runs with your permissions. It cannot read or write outside its own folder
(names that lead out of it, by `..`, a full path elsewhere, or a symbolic link,
are errors), and imports are confined the same way. It can still do anything
*inside* that folder: overwrite the program's own files, fill the disk, or burn
CPU. Treat a downloaded `.vkd` file the way you would a downloaded `.py` or `.sh`.

## Limits

Programs are bounded so that mistakes (and hostile files) fail with a kind error
instead of taking the computer down: call depth, nesting, file and download
sizes (100 MB / 10 MB), image pixels (25 million, checked from the header before
decoding), sound and window sizes, and AI answer length are all capped. See
`docs/LANGUAGE_SPEC.md` for the language-side limits.

## The network

`fetch()` and `ask()` use http/https only, verify certificates with your
operating system's trust store, never send your AI key to a different site than
the one asked, and never follow an https address down to plain http. An AI
service you configure receives the messages you send it, obviously — choose one
you trust with them. Your AI key is stored readable only by your user
(`~/.config/vokadra/settings.json`, or the Windows equivalent); anyone with
access to your account can read it.

## Embedding

Importing the `vokadra` package changes nothing in your process. Creating a
`Session` raises Python's integer-string conversion limit and recursion limit
for the rest of the process, because VOKADRA integers are unbounded and programs
nest deeply. Run untrusted programs in a separate process or account if that
matters to you.

## Reporting

Please report vulnerabilities privately to the maintainer rather than opening a
public issue.
