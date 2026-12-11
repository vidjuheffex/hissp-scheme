# Pinned documentation inputs

Chibi Scribble is taken verbatim from [Chibi-Scheme f4e6258c44a49fb58d91386c48f7de05c0dc7fd0](https://github.com/ashinn/chibi-scheme/tree/f4e6258c44a49fb58d91386c48f7de05c0dc7fd0/lib/chibi).
The original parser and test cases are unchanged; see chibi/COPYING.
The two test-only compatibility libraries supply the small portion of Chibi's
test and string interfaces used by its Scribble tests. They are not a port
of those libraries. The string helper bodies come from the upstream portable
branch of chibi/string.sld.

The input sources are for the documentation build, not the installed compiler
or browser runtime. See sources.json for exact upstream file identities.

The R7RS report source is pinned to the errata branch revision in the manifest.
Its adaptation permission is in r7rs/intro.tex and attribution in r7rs/first.tex.
The SRFI 158 and 215 snapshots retain their original documentation licenses.
The generated site includes the notices and links to the full specifications.
No Scheme Index content is redistributed.

Update the recorded revision and blob hashes together with the source files.
