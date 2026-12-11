;;> Packed numeric vectors have twelve type-specific libraries with mapping, folding and slicing operations. This base library provides basic operations for all twelve types. Each corresponding \code{(scheme vector TAG)} library and \code{(scheme vector base)} is a thin re-export. The separate \code{(scheme vector)} library supplies ordinary vectors (SRFI 133), not an aggregate of numeric vectors.
;;>
;;> A \code{u8vector} is a Scheme bytevector, including through \code{(scheme vector u8)}. Numeric vector literals work in source, the REPL and \code{read}.
;;>
;;> \codeblock{
;;> (import (scheme base) (srfi 160 s16))
;;> (s16vector->list (s16vector-map (lambda (x) (* 2 x)) #s16(-3 0 7)))
;;> ;; => (-6 0 14)
;;> }
(define-library (srfi 160 base)
  (export u8? u8vector? make-u8vector u8vector u8vector-length u8vector-ref
          u8vector-set! u8vector->list list->u8vector s8? s8vector? make-s8vector
          s8vector s8vector-length s8vector-ref s8vector-set! s8vector->list
          list->s8vector u16? u16vector? make-u16vector u16vector u16vector-length
          u16vector-ref u16vector-set! u16vector->list list->u16vector s16? s16vector?
          make-s16vector s16vector s16vector-length s16vector-ref s16vector-set!
          s16vector->list list->s16vector u32? u32vector? make-u32vector u32vector
          u32vector-length u32vector-ref u32vector-set! u32vector->list
          list->u32vector s32? s32vector? make-s32vector s32vector s32vector-length
          s32vector-ref s32vector-set! s32vector->list list->s32vector u64? u64vector?
          make-u64vector u64vector u64vector-length u64vector-ref u64vector-set!
          u64vector->list list->u64vector s64? s64vector? make-s64vector s64vector
          s64vector-length s64vector-ref s64vector-set! s64vector->list
          list->s64vector f32? f32vector? make-f32vector f32vector f32vector-length
          f32vector-ref f32vector-set! f32vector->list list->f32vector f64? f64vector?
          make-f64vector f64vector f64vector-length f64vector-ref f64vector-set!
          f64vector->list list->f64vector c64? c64vector? make-c64vector c64vector
          c64vector-length c64vector-ref c64vector-set! c64vector->list
          list->c64vector c128? c128vector? make-c128vector c128vector
          c128vector-length c128vector-ref c128vector-set! c128vector->list
          list->c128vector)
  (import ocotillo.lang.dot_syntax)
  (begin
    (ocotillo.runtime.srfi160_runtime..bind_operations (builtins..globals) "base")))
