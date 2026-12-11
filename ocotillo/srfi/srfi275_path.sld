;; SRFI 275: path.
(define-library (srfi 275 path)
  (export path? path-segments empty-path empty-absolute-path path=? path-length path-ref
          path-update relative-path? absolute-path? empty-path? rfc3987-path-abempty?
          rfc3987-path-absolute? rfc3987-path-rootless? rfc3987-path-noscheme? path-string?
          path->string string->path string->absolute-path string->relative-path
          list->absolute-path list->relative-path remove-dot-segments merge-paths build-path
          char-set:path)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax)
  (begin
    (define path? ocotillo.runtime.srfi275_path..path_q)
    (define path-segments ocotillo.runtime.srfi275_path..path_segments)
    (define empty-path ocotillo.runtime.srfi275_path..empty_path)
    (define empty-absolute-path ocotillo.runtime.srfi275_path..empty_absolute_path)
    (define path=? ocotillo.runtime.srfi275_path..path_eq)
    (define path-length ocotillo.runtime.srfi275_path..path_length)
    (define path-ref ocotillo.runtime.srfi275_path..path_ref)
    (define path-update ocotillo.runtime.srfi275_path..path_update)
    (define relative-path? ocotillo.runtime.srfi275_path..relative_path_q)
    (define absolute-path? ocotillo.runtime.srfi275_path..absolute_path_q)
    (define empty-path? ocotillo.runtime.srfi275_path..empty_path_q)
    (define rfc3987-path-abempty? ocotillo.runtime.srfi275_path..rfc3987_path_abempty_q)
    (define rfc3987-path-absolute? ocotillo.runtime.srfi275_path..rfc3987_path_absolute_q)
    (define rfc3987-path-rootless? ocotillo.runtime.srfi275_path..rfc3987_path_rootless_q)
    (define rfc3987-path-noscheme? ocotillo.runtime.srfi275_path..rfc3987_path_noscheme_q)
    (define path-string? ocotillo.runtime.srfi275_path..path_string_q)
    (define path->string ocotillo.runtime.srfi275_path..path_to_string)
    (define string->path ocotillo.runtime.srfi275_path..string_to_path)
    (define string->absolute-path ocotillo.runtime.srfi275_path..string_to_absolute_path)
    (define string->relative-path ocotillo.runtime.srfi275_path..string_to_relative_path)
    (define list->absolute-path ocotillo.runtime.srfi275_path..list_to_absolute_path)
    (define list->relative-path ocotillo.runtime.srfi275_path..list_to_relative_path)
    (define remove-dot-segments ocotillo.runtime.srfi275_path..remove_dot_segments)
    (define merge-paths ocotillo.runtime.srfi275_path..merge_paths)
    (define build-path ocotillo.runtime.srfi275_path..build_path)
    (define char-set:path ocotillo.runtime.srfi275_components..PATH)))
