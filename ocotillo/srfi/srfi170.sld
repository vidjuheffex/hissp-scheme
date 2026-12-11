;;> POSIX facilities depend on the host platform. Calls to unavailable facilities report POSIX errors at use time. Use \code{guard} with \code{posix-error?} and \code{posix-error-name} to handle errors such as \code{ENOENT} and \code{ENOSYS}.
(define-library (srfi 170)
  (export posix-error? posix-error-name posix-error-message
          binary-input textual-input binary-output textual-output binary-input/output
          buffer-none buffer-block buffer-line
          open/append open/create open/exclusive open/nofollow open/truncate
          open-file fd->port
          create-directory create-fifo create-hard-link create-symlink read-symlink rename-file delete-directory
          owner/unchanged group/unchanged set-file-owner set-file-mode
          time/now time/unchanged set-file-times truncate-file
          file-info file-info? file-info:device file-info:inode file-info:mode file-info:nlinks file-info:uid file-info:gid
          file-info:rdev file-info:size file-info:blksize file-info:blocks file-info:atime file-info:mtime file-info:ctime
          file-info-directory? file-info-fifo? file-info-symlink? file-info-regular? file-info-socket? file-info-device?
          directory-files make-directory-files-generator open-directory read-directory close-directory real-path file-space
          temp-file-prefix create-temp-file call-with-temporary-filename
          umask set-umask! current-directory set-current-directory! pid nice
          user-uid user-gid user-effective-uid user-effective-gid user-supplementary-gids
          user-info user-info? user-info:name user-info:uid user-info:gid user-info:home-dir user-info:shell
          user-info:full-name user-info:parsed-full-name group-info group-info? group-info:name group-info:gid
          posix-time monotonic-time set-environment-variable! delete-environment-variable! terminal?)
  (import ocotillo.lang.dot_syntax)
  (import (scheme base)
          (prefix ocotillo.runtime.srfi170_runtime rt-)
          (only stat S-ISDIR S-ISFIFO S-ISLNK S-ISREG S-ISSOCK))
  (begin
    (define posix-error? rt-posix-error-q)
    (define posix-error-name rt-posix-error-name)
    (define posix-error-message rt-posix-error-message)

    (define binary-input rt-binary-input)
    (define textual-input rt-textual-input)
    (define binary-output rt-binary-output)
    (define textual-output rt-textual-output)
    (define binary-input/output rt-binary-input-output)

    (define buffer-none rt-buffer-none)
    (define buffer-block rt-buffer-block)
    (define buffer-line rt-buffer-line)

    (define open/append rt-open-append)
    (define open/create rt-open-create)
    (define open/exclusive rt-open-exclusive)
    (define open/nofollow rt-open-nofollow)
    (define open/truncate rt-open-truncate)

    (define open-file rt-open-file)
    (define fd->port rt-fd-to-port)

    (define create-directory rt-create-directory)
    (define create-fifo rt-create-fifo)
    (define create-hard-link rt-create-hard-link)
    (define create-symlink rt-create-symlink)
    (define read-symlink rt-read-symlink)
    (define rename-file rt-rename-file)
    (define delete-directory rt-delete-directory)

    (define owner/unchanged rt-owner-unchanged)
    (define group/unchanged rt-group-unchanged)
    (define set-file-owner rt-set-file-owner)
    (define set-file-mode rt-set-file-mode)

    (define time/now rt-time-now)
    (define time/unchanged rt-time-unchanged)
    (define set-file-times rt-set-file-times)
    (define truncate-file rt-truncate-file)

    (define file-info rt-file-info)
    (define file-info? rt-file-info-q)
    (define file-info:device rt-file-info-device)
    (define file-info:inode rt-file-info-inode)
    (define file-info:mode rt-file-info-mode)
    (define file-info:nlinks rt-file-info-nlinks)
    (define file-info:uid rt-file-info-uid)
    (define file-info:gid rt-file-info-gid)

    (define file-info:rdev rt-file-info-rdev)
    (define file-info:size rt-file-info-size)
    (define file-info:blksize rt-file-info-blksize)
    (define file-info:blocks rt-file-info-blocks)
    (define file-info:atime rt-file-info-atime)
    (define file-info:mtime rt-file-info-mtime)
    (define file-info:ctime rt-file-info-ctime)

    (define file-info-directory? (lambda (info) (S-ISDIR (file-info:mode info))))
    (define file-info-fifo? (lambda (info) (S-ISFIFO (file-info:mode info))))
    (define file-info-symlink? (lambda (info) (S-ISLNK (file-info:mode info))))
    (define file-info-regular? (lambda (info) (S-ISREG (file-info:mode info))))
    (define file-info-socket? (lambda (info) (S-ISSOCK (file-info:mode info))))
    (define file-info-device? rt-file-info-device-q)

    ;;> In the browser, \code{(directory-files "/tmp")} lists the REPL's virtual filesystem.
    (define directory-files rt-directory-files)
    (define make-directory-files-generator rt-make-directory-files-generator)
    (define open-directory rt-Directory)
    (define read-directory (lambda (dir) (.read dir)))
    (define close-directory (lambda (dir) (.close dir)))
    (define real-path rt-real-path)
    (define file-space rt-file-space)

    (define temp-file-prefix rt-temp-file-prefix)
    (define create-temp-file rt-create-temp-file)
    (define call-with-temporary-filename rt-call-with-temporary-filename)

    (define umask rt-umask)
    (define set-umask! rt-set-umask)
    (define current-directory rt-current-directory)
    (define set-current-directory! rt-set-current-directory)
    (define pid rt-pid)
    (define nice rt-nice)

    (define user-uid rt-user-uid)
    (define user-gid rt-user-gid)
    (define user-effective-uid rt-user-effective-uid)
    (define user-effective-gid rt-user-effective-gid)
    (define user-supplementary-gids rt-user-supplementary-gids)

    (define user-info rt-user-info)
    (define user-info? rt-user-info-q)
    (define user-info:name rt-user-info-name)
    (define user-info:uid rt-user-info-uid)
    (define user-info:gid rt-user-info-gid)
    (define user-info:home-dir rt-user-info-home-dir)
    (define user-info:shell rt-user-info-shell)

    (define user-info:full-name rt-user-info-full-name)
    (define user-info:parsed-full-name rt-user-info-parsed-full-name)
    (define group-info rt-group-info)
    (define group-info? rt-group-info-q)
    (define group-info:name rt-group-info-name)
    (define group-info:gid rt-group-info-gid)

    (define posix-time rt-posix-time)
    (define monotonic-time rt-monotonic-time)
    (define set-environment-variable! rt-set-environment-variable)
    (define delete-environment-variable! rt-delete-environment-variable)
    (define terminal? rt-terminal-q)))
