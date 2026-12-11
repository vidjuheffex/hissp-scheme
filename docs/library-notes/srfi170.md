# SRFI 170

`(srfi 170)` exposes POSIX operations including `directory-files`, `file-info`,
temporary files, clocks, and user and group lookup. In the browser,
`(directory-files "/tmp")` lists files in the REPL's virtual filesystem.
Host facilities depend on the platform. Use `guard` with `posix-error?` and
`posix-error-name` to handle errors such as `ENOENT` and `ENOSYS`.
