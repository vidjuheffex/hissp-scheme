;;> The representation is the base Python \code{bytearray}. Canonical R7RS-small constructors, u8, copy, append and UTF-8 bindings are retained, with R6RS signed/unsigned integer, native-endian, IEEE, list-conversion, UTF-16/32, equality and fill operations added. Base bytevector bounds and copy argument order retain their canonical R7RS-small behavior.
(define-library (scheme bytevector)
  (export endianness native-endianness bytevector bytevector? make-bytevector bytevector-length
          bytevector-append
          bytevector=? bytevector-fill! bytevector-copy bytevector-copy!
          bytevector-u8-ref bytevector-u8-set! bytevector-s8-ref bytevector-s8-set!
          bytevector-uint-ref bytevector-sint-ref bytevector-uint-set! bytevector-sint-set!
          bytevector->u8-list u8-list->bytevector bytevector->uint-list
          bytevector->sint-list uint-list->bytevector sint-list->bytevector
          bytevector-u16-ref bytevector-s16-ref bytevector-u16-set! bytevector-s16-set!
          bytevector-u16-native-ref bytevector-s16-native-ref bytevector-u16-native-set! bytevector-s16-native-set!
          bytevector-u32-ref bytevector-s32-ref bytevector-u32-set! bytevector-s32-set!
          bytevector-u32-native-ref bytevector-s32-native-ref bytevector-u32-native-set! bytevector-s32-native-set!
          bytevector-u64-ref bytevector-s64-ref bytevector-u64-set! bytevector-s64-set!
          bytevector-u64-native-ref bytevector-s64-native-ref bytevector-u64-native-set! bytevector-s64-native-set!
          bytevector-ieee-single-ref bytevector-ieee-single-set! bytevector-ieee-single-native-ref bytevector-ieee-single-native-set!
          bytevector-ieee-double-ref bytevector-ieee-double-set! bytevector-ieee-double-native-ref bytevector-ieee-double-native-set!
          string->utf8 string->utf16 string->utf32 utf8->string utf16->string utf32->string)
  (import (scheme base)
          (only ocotillo.runtime.r6rs_bytevectors
                native_endianness bytevector_equal bytevector_fill_bang
                integer_ref integer_set bytevector_to_u8_list u8_list_to_bytevector
                bytevector_to_integer_list integer_list_to_bytevector float_ref
                float_set string_to_utf16 string_to_utf32 utf16_to_string utf32_to_string))
  (begin
    (define-syntax endianness
      (syntax-rules (big little)
        ((_ big) 'big)
        ((_ little) 'little)
        ((_ other) (syntax-error "endianness expects big or little" other))))
    (define (check-native-index k alignment who)
      (unless (and (integer? k) (= (modulo k alignment) 0)) (error who "index is not naturally aligned" k))
      k)
    (define native-endianness native_endianness)
    (define bytevector=? bytevector_equal)
    (define bytevector-fill! bytevector_fill_bang)
    (define (bytevector-s8-ref bv k) (let ((n (bytevector-u8-ref bv k))) (if (>= n 128) (- n 256) n)))
    (define (bytevector-s8-set! bv k n)
      (unless (and (integer? n) (<= -128 n 127)) (error "bytevector-s8-set!: out of range" n))
      (bytevector-u8-set! bv k (modulo n 256)))
    (define (bytevector-uint-ref bv k order size) (integer_ref bv k order size #f))
    (define (bytevector-sint-ref bv k order size) (integer_ref bv k order size #t))
    (define (bytevector-uint-set! bv k n order size) (integer_set bv k n order size #f))
    (define (bytevector-sint-set! bv k n order size) (integer_set bv k n order size #t))
    (define (bytevector->u8-list bv) (bytevector_to_u8_list bv))
    (define (u8-list->bytevector xs) (u8_list_to_bytevector xs))
    (define (bytevector->uint-list bv order size) (bytevector_to_integer_list bv order size #f))
    (define (bytevector->sint-list bv order size) (bytevector_to_integer_list bv order size #t))
    (define (uint-list->bytevector xs order size) (integer_list_to_bytevector xs order size #f))
    (define (sint-list->bytevector xs order size) (integer_list_to_bytevector xs order size #t))
    (define (bytevector-u16-ref bv k e) (bytevector-uint-ref bv k e 2))
    (define (bytevector-s16-ref bv k e) (bytevector-sint-ref bv k e 2))
    (define (bytevector-u16-set! bv k n e) (bytevector-uint-set! bv k n e 2))
    (define (bytevector-s16-set! bv k n e) (bytevector-sint-set! bv k n e 2))
    (define (bytevector-u16-native-ref bv k) (bytevector-u16-ref bv (check-native-index k 2 "bytevector-u16-native-ref") (native-endianness)))
    (define (bytevector-s16-native-ref bv k) (bytevector-s16-ref bv (check-native-index k 2 "bytevector-s16-native-ref") (native-endianness)))
    (define (bytevector-u16-native-set! bv k n) (bytevector-u16-set! bv (check-native-index k 2 "bytevector-u16-native-set!") n (native-endianness)))
    (define (bytevector-s16-native-set! bv k n) (bytevector-s16-set! bv (check-native-index k 2 "bytevector-s16-native-set!") n (native-endianness)))
    (define (bytevector-u32-ref bv k e) (bytevector-uint-ref bv k e 4))
    (define (bytevector-s32-ref bv k e) (bytevector-sint-ref bv k e 4))
    (define (bytevector-u32-set! bv k n e) (bytevector-uint-set! bv k n e 4))
    (define (bytevector-s32-set! bv k n e) (bytevector-sint-set! bv k n e 4))
    (define (bytevector-u32-native-ref bv k) (bytevector-u32-ref bv (check-native-index k 4 "bytevector-u32-native-ref") (native-endianness)))
    (define (bytevector-s32-native-ref bv k) (bytevector-s32-ref bv (check-native-index k 4 "bytevector-s32-native-ref") (native-endianness)))
    (define (bytevector-u32-native-set! bv k n) (bytevector-u32-set! bv (check-native-index k 4 "bytevector-u32-native-set!") n (native-endianness)))
    (define (bytevector-s32-native-set! bv k n) (bytevector-s32-set! bv (check-native-index k 4 "bytevector-s32-native-set!") n (native-endianness)))
    (define (bytevector-u64-ref bv k e) (bytevector-uint-ref bv k e 8))
    (define (bytevector-s64-ref bv k e) (bytevector-sint-ref bv k e 8))
    (define (bytevector-u64-set! bv k n e) (bytevector-uint-set! bv k n e 8))
    (define (bytevector-s64-set! bv k n e) (bytevector-sint-set! bv k n e 8))
    (define (bytevector-u64-native-ref bv k) (bytevector-u64-ref bv (check-native-index k 8 "bytevector-u64-native-ref") (native-endianness)))
    (define (bytevector-s64-native-ref bv k) (bytevector-s64-ref bv (check-native-index k 8 "bytevector-s64-native-ref") (native-endianness)))
    (define (bytevector-u64-native-set! bv k n) (bytevector-u64-set! bv (check-native-index k 8 "bytevector-u64-native-set!") n (native-endianness)))
    (define (bytevector-s64-native-set! bv k n) (bytevector-s64-set! bv (check-native-index k 8 "bytevector-s64-native-set!") n (native-endianness)))
    (define (bytevector-ieee-single-ref bv k e) (float_ref bv k e 4))
    (define (bytevector-ieee-single-set! bv k x e) (float_set bv k x e 4))
    (define (bytevector-ieee-single-native-ref bv k) (bytevector-ieee-single-ref bv k (native-endianness)))
    (define (bytevector-ieee-single-native-set! bv k x) (bytevector-ieee-single-set! bv k x (native-endianness)))
    (define (bytevector-ieee-double-ref bv k e) (float_ref bv k e 8))
    (define (bytevector-ieee-double-set! bv k x e) (float_set bv k x e 8))
    (define (bytevector-ieee-double-native-ref bv k) (bytevector-ieee-double-ref bv k (native-endianness)))
    (define (bytevector-ieee-double-native-set! bv k x) (bytevector-ieee-double-set! bv k x (native-endianness)))
    (define (string->utf16 s . e) (string_to_utf16 s (if (null? e) 'big (car e))))
    (define (string->utf32 s . e) (string_to_utf32 s (if (null? e) 'big (car e))))
    (define (utf16->string bv e . mandatory) (utf16_to_string bv e (and (not (null? mandatory)) (car mandatory))))
    (define (utf32->string bv e . mandatory) (utf32_to_string bv e (and (not (null? mandatory)) (car mandatory))))))
