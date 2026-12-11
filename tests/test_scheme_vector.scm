(import (scheme base) (scheme eval) (srfi 64))

(test-begin "scheme-vector facades")

;; Representative end-to-end construction and conversion for every adopted
;; type facade. SRFI-160's broader operation/range matrix remains in its suite.
(test-equal "s8 facade behavior" '(-2 7)
  ((eval 's8vector->list (environment '(scheme vector s8)))
   ((eval 's8vector (environment '(scheme vector s8))) -2 7)))
(test-equal "u8 facade behavior" '(0 255)
  ((eval 'u8vector->list (environment '(scheme vector u8)))
   ((eval 'u8vector (environment '(scheme vector u8))) 0 255)))
(test-equal "s16 facade behavior" '(-300 700)
  ((eval 's16vector->list (environment '(scheme vector s16)))
   ((eval 's16vector (environment '(scheme vector s16))) -300 700)))
(test-equal "u16 facade behavior" '(300 700)
  ((eval 'u16vector->list (environment '(scheme vector u16)))
   ((eval 'u16vector (environment '(scheme vector u16))) 300 700)))
(test-equal "s32 facade behavior" '(-300000 700000)
  ((eval 's32vector->list (environment '(scheme vector s32)))
   ((eval 's32vector (environment '(scheme vector s32))) -300000 700000)))
(test-equal "u32 facade behavior" '(300000 700000)
  ((eval 'u32vector->list (environment '(scheme vector u32)))
   ((eval 'u32vector (environment '(scheme vector u32))) 300000 700000)))
(test-equal "s64 facade behavior" '(-30000000000 70000000000)
  ((eval 's64vector->list (environment '(scheme vector s64)))
   ((eval 's64vector (environment '(scheme vector s64))) -30000000000 70000000000)))
(test-equal "u64 facade behavior" '(30000000000 70000000000)
  ((eval 'u64vector->list (environment '(scheme vector u64)))
   ((eval 'u64vector (environment '(scheme vector u64))) 30000000000 70000000000)))
(test-equal "f32 facade behavior" '(1.25 2.5)
  ((eval 'f32vector->list (environment '(scheme vector f32)))
   ((eval 'f32vector (environment '(scheme vector f32))) 1.25 2.5)))
(test-equal "f64 facade behavior" '(1.25 2.5)
  ((eval 'f64vector->list (environment '(scheme vector f64)))
   ((eval 'f64vector (environment '(scheme vector f64))) 1.25 2.5)))
(test-equal "c64 facade behavior" '(1.0+2.0i)
  ((eval 'c64vector->list (environment '(scheme vector c64)))
   ((eval 'c64vector (environment '(scheme vector c64))) 1.0+2.0i)))
(test-equal "c128 facade behavior" '(1.0+2.0i)
  ((eval 'c128vector->list (environment '(scheme vector c128)))
   ((eval 'c128vector (environment '(scheme vector c128))) 1.0+2.0i)))

;; Basic facade exports and typed facade exports retain the canonical source
;; procedure object, including operations shared by base and u8.
(test-assert "u8 facade preserves SRFI-160 constructor identity"
  (eq? (eval 'u8vector (environment '(scheme vector u8)))
       (eval 'u8vector (environment '(srfi 160 u8)))))
(test-assert "base facade preserves SRFI-160 basic identity"
  (eq? (eval 's16vector (environment '(scheme vector base)))
       (eval 's16vector (environment '(srfi 160 base)))))

;; u8 stays the same mutable storage as R7RS bytevectors across facade imports.
(define facade-bytes ((eval 'u8vector (environment '(scheme vector u8))) 4 5))
(test-assert "u8 facade value is a bytevector" (bytevector? facade-bytes))
(test-assert "bytevector is a u8vector through facade"
  ((eval 'u8vector? (environment '(scheme vector u8))) (bytevector 1 2)))
(test-assert "u8 facade storage is recognized by vector base"
  ((eval 'u8vector? (environment '(scheme vector base))) facade-bytes))
((eval 'u8vector-set! (environment '(scheme vector u8))) facade-bytes 0 9)
(test-equal "u8 mutation visible through bytevector API" 9
  (bytevector-u8-ref facade-bytes 0))
(test-equal "u8 mutation visible through base facade" 9
  ((eval 'u8vector-ref (environment '(scheme vector base))) facade-bytes 0))
(bytevector-u8-set! facade-bytes 1 8)
(test-equal "bytevector mutation visible through u8 facade" 8
  ((eval 'u8vector-ref (environment '(scheme vector u8))) facade-bytes 1))
((eval 'u8vector-set! (environment '(scheme vector base))) facade-bytes 0 6)
(test-equal "base facade mutation visible through bytevector API" 6
  (bytevector-u8-ref facade-bytes 0))

;; Import-set modifiers operate over the facade's declared public surface.
(test-equal "only modifier" '(1 2)
  ((eval 'u8vector->list
         (environment '(only (scheme vector u8) u8vector u8vector->list)))
   ((eval 'u8vector (environment '(only (scheme vector u8) u8vector))) 1 2)))
(test-equal "prefix modifier" '(3 4)
  ((eval 'pref-u8vector->list
         (environment '(prefix (only (scheme vector u8)
                                     u8vector u8vector->list) pref-)))
   ((eval 'pref-u8vector
         (environment '(prefix (only (scheme vector u8) u8vector) pref-))) 3 4)))
(test-equal "rename modifier" '(5 6)
  ((eval 'byte-list
         (environment '(rename (only (scheme vector u8) u8vector->list)
                               (u8vector->list byte-list))))
   ((eval 'u8vector (environment '(only (scheme vector u8) u8vector))) 5 6)))
(test-equal "except modifier keeps selected exports"
  '(7 8)
  ((eval 'u8vector->list (environment '(except (scheme vector u8) u8vector=)))
   ((eval 'u8vector (environment '(only (scheme vector u8) u8vector))) 7 8)))
(test-error "except removes selected facade export" #t
  (eval 'u8vector= (environment '(except (scheme vector u8) u8vector=))))
(test-error "typed facade does not leak unrelated base names" #t
  (eval 'make-vector (environment '(scheme vector u8))))
(test-assert "ordinary vector facade is separate from numeric vectors"
  ((eval 'vector? (environment '(scheme vector))) (vector 1 2)))
(test-error "ordinary vector facade is not a numeric aggregate" #t
  (eval 'u8vector (environment '(scheme vector))))
(test-end "scheme-vector facades")
