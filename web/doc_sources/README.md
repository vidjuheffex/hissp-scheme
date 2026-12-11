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
The unchanged TeX files are stored in r7rs.zip. The build reads the ZIP directly
and verifies every member against its original Git blob hash.
Its adaptation permission is in the archive's r7rs/intro.tex and attribution
in r7rs/first.tex.
SRFI specifications are linked, not copied, scraped or downloaded.
The generated site includes the report and Scribble notices.
No Scheme Index content is redistributed.

To reconstruct the pinned archive, run the refresh command from the repository
root:

    uv run --locked python -m web.refresh_docs

To deliberately update the snapshot, pass --revision followed by a full
upstream commit hash. The command stages and validates the archive, rejects
lost documentation entries and changes to the report's permission notice,
and updates the archive and manifest together after validation. Review the
upstream changes and run make test before committing an update. This is the
only documentation command that downloads upstream report files.
