(import (scheme base) (srfi 64) (srfi 128)
        (srfi 160 base) (srfi 160 s8) (srfi 160 u8) (srfi 160 s16) (srfi 160 u16)
        (srfi 160 s32) (srfi 160 u32) (srfi 160 s64) (srfi 160 u64)
        (srfi 160 f32) (srfi 160 f64) (srfi 160 c64) (srfi 160 c128))

(test-begin "SRFI 160 homogeneous numeric vectors")
(define (check-integer-range pred construct element-ref low high)
  (test-assert (and (pred low) (pred high)))
  (test-assert (not (pred (- low 1))))
  (test-assert (not (pred (+ high 1))))
  (test-assert (not (pred #t)))
  (test-assert (not (pred 2.0)))
  (let ((vec (construct low high)))
    (test-equal low (element-ref vec 0))
    (test-equal high (element-ref vec 1))))
(check-integer-range s8? s8vector s8vector-ref -128 127)
(check-integer-range u8? u8vector u8vector-ref 0 255)
(check-integer-range s16? s16vector s16vector-ref -32768 32767)
(check-integer-range u16? u16vector u16vector-ref 0 65535)
(check-integer-range s32? s32vector s32vector-ref -2147483648 2147483647)
(check-integer-range u32? u32vector u32vector-ref 0 4294967295)
(check-integer-range s64? s64vector s64vector-ref -9223372036854775808 9223372036854775807)
(check-integer-range u64? u64vector u64vector-ref 0 18446744073709551615)

(define bytes160 (bytevector 0 1 2 3))
(test-assert "u8 is a bytevector" (bytevector? (u8vector 0)))
(test-assert "bytevector is u8" (u8vector? bytes160))
(u8vector-set! bytes160 0 7)
(test-equal 7 (bytevector-u8-ref bytes160 0))
(bytevector-u8-set! bytes160 1 9)
(test-equal "bytevector mutation is visible through u8" 9
            (u8vector-ref bytes160 1))
(u8vector-copy! bytes160 1 bytes160 0 3)
(test-equal "overlapping copy, destination follows source" (bytevector 7 7 9 2) bytes160)
(u8vector-copy! bytes160 0 bytes160 1 4)
(test-equal "overlapping copy, destination precedes source" (bytevector 7 9 2 2) bytes160)
(test-error "unfold validates u8 values" TypeError
            (u8vector-unfold (lambda (i state) (values #t state)) 1 #f))

;; Exercise the full integer range and the core checked operations separately
;; for every integer library. SRFI 160 makes invalid elements/ranges errors,
;; but does not prescribe the host exception class; these classes reflect the
;; current interpreter's test harness rather than additional SRFI guarantees.
(define (check-integer-matrix pred construct ref set copy fill copy-into unfold
                              low high)
  (let* ((outside-low (- low 1))
         (outside-high (+ high 1))
         (vec (construct low high))
         (duplicate (copy vec 0 2)))
    (test-assert (and (pred low) (pred high)))
    (test-assert (and (not (pred outside-low)) (not (pred outside-high))))
    (test-equal low (ref vec 0))
    (test-equal high (ref vec 1))
    (set duplicate 0 high)
    (test-equal "copy returns independent storage" low (ref vec 0))
    (test-equal high (ref duplicate 0))
    (fill vec low 0 1)
    (test-equal low (ref vec 0))
    (test-error "constructor rejects below-minimum integer" TypeError
                (construct outside-low))
    (test-error "constructor rejects above-maximum integer" TypeError
                (construct outside-high))
    (test-error "setter rejects out-of-range integer" TypeError
                (set vec 0 outside-high))
    (test-error "fill rejects out-of-range integer" TypeError
                (fill vec outside-low))
    (test-error "unfold rejects out-of-range integer" TypeError
                (unfold (lambda (i seed) (values outside-high seed)) 1 #f))
    (test-error "ref rejects index at length" IndexError (ref vec 2))
    (test-error "copy rejects end beyond length" IndexError (copy vec 0 3))
    (test-error "copy! rejects destination range beyond length" IndexError
                (copy-into vec 1 duplicate 0 2))))
(check-integer-matrix s8? s8vector s8vector-ref s8vector-set!
                      s8vector-copy s8vector-fill! s8vector-copy! s8vector-unfold
                      -128 127)
(check-integer-matrix u8? u8vector u8vector-ref u8vector-set!
                      u8vector-copy u8vector-fill! u8vector-copy! u8vector-unfold
                      0 255)
(check-integer-matrix s16? s16vector s16vector-ref s16vector-set!
                      s16vector-copy s16vector-fill! s16vector-copy! s16vector-unfold
                      -32768 32767)
(check-integer-matrix u16? u16vector u16vector-ref u16vector-set!
                      u16vector-copy u16vector-fill! u16vector-copy! u16vector-unfold
                      0 65535)
(check-integer-matrix s32? s32vector s32vector-ref s32vector-set!
                      s32vector-copy s32vector-fill! s32vector-copy! s32vector-unfold
                      -2147483648 2147483647)
(check-integer-matrix u32? u32vector u32vector-ref u32vector-set!
                      u32vector-copy u32vector-fill! u32vector-copy! u32vector-unfold
                      0 4294967295)
(check-integer-matrix s64? s64vector s64vector-ref s64vector-set!
                      s64vector-copy s64vector-fill! s64vector-copy! s64vector-unfold
                      -9223372036854775808 9223372036854775807)
(check-integer-matrix u64? u64vector u64vector-ref u64vector-set!
                      u64vector-copy u64vector-fill! u64vector-copy! u64vector-unfold
                      0 18446744073709551615)

;; SRFI 160 specifies inexact element categories and relative precision/range,
;; not an exact IEEE format, rounding mode, overflow, or special-value policy.
;; Avoid treating one host's f32 rounding or NaN/Infinity behavior as normative.
(test-assert "f32 accepts inexact real" (f32? 1.25))
(test-assert "f64 accepts inexact real" (f64? 1.25))
(test-assert "f32 rejects exact integer" (not (f32? 1)))
(test-assert "f64 rejects exact integer" (not (f64? 1)))
(test-assert (inexact? (f32vector-ref (f32vector 16777217.0) 0)))
(test-assert (inexact? (f64vector-ref (f64vector 16777217.0) 0)))
(let ((small-precision (f32vector 16777216.0 16777217.0))
      (large-precision (f64vector 16777216.0 16777217.0)))
  (test-assert "f64 preserves distinctions made by f32"
               (or (= (f32vector-ref small-precision 0)
                      (f32vector-ref small-precision 1))
                   (not (= (f64vector-ref large-precision 0)
                           (f64vector-ref large-precision 1))))))
(test-error "f32 constructor rejects exact values" TypeError (f32vector 1))
(test-error "f64 setter rejects exact values" TypeError
            (f64vector-set! (f64vector 1.0) 0 1))
(test-assert "c64 accepts inexact complex" (c64? 1.25+2.5i))
(test-assert "c128 accepts inexact complex" (c128? 1.25+2.5i))
(test-equal "c64 stores both inexact components" 1.25+2.5i
            (c64vector-ref (c64vector 1.25+2.5i) 0))
(test-equal "c128 stores both inexact components" -3.5+4.25i
            (c128vector-ref (c128vector -3.5+4.25i) 0))
(test-error "c64 rejects exact integer components" TypeError (c64vector 1+2i))
(test-error "c128 setter rejects exact real" TypeError
            (c128vector-set! (c128vector 1.0+2.0i) 0 1))
(test-equal "c64 complex list conversion round trip"
            '(1.25+2.5i)
            (c64vector->list (list->c64vector
                              (c64vector->list (c64vector 1.25+2.5i)))))
(test-equal "c128 vector conversion round trip"
            '(3.25-4.5i)
            (c128vector->list (vector->c128vector
                               (c128vector->vector (c128vector 3.25-4.5i)))))
(test-assert "c128 preserves any precision distinction made by c64"
             (let ((lo (c64vector 16777216.0+0.0i 16777217.0+0.0i))
                   (hi (c128vector 16777216.0+0.0i 16777217.0+0.0i)))
               (or (= (c64vector-ref lo 0) (c64vector-ref lo 1))
                   (not (= (c128vector-ref hi 0) (c128vector-ref hi 1))))))

;; Shared signatures: [start,end) ranges, shortest-vector iteration, and
;; overlap-safe copy! behavior are inherited by all type-specific operations.
(define range160 (u16vector 10 20 30 40))
(test-equal '(20 30) (u16vector->list (u16vector-copy range160 1 3)))
(test-equal '(1 2) (u16vector->list (u16vector-map + (u16vector 1 2 3)
                                                    (u16vector 0 0))))
(test-equal '(9 1 2) (u16vector->list
                        (u16vector-append-subvectors (u16vector 8 9) 1 2
                                                      (u16vector 1 2 3) 0 2)))
(test-error "non-exact range argument rejected" ValueError
            (u16vector-copy range160 0 2.0))
(test-error "reversed range rejected" IndexError (u16vector-copy range160 3 2))
(test-error "wrong vector type rejected" TypeError
            (u16vector-copy (s16vector 1 2)))
(define overlap160 (s32vector 1 2 3 4 5))
(s32vector-copy! overlap160 1 overlap160 0 4)
(test-equal '(1 1 2 3 4) (s32vector->list overlap160))
(s32vector-copy! overlap160 0 overlap160 1 5)
(test-equal '(1 2 3 4 4) (s32vector->list overlap160))
(test-error "copy! source range checked" IndexError
            (s32vector-copy! overlap160 0 overlap160 0 6))
(test-error "copy! destination range checked" IndexError
            (s32vector-copy! overlap160 4 overlap160 0 2))


(define seq160 (s16vector 1 2 3 4))
(test-equal '(4 5) (s16vector->list (s16vector-map + seq160 (s16vector 3 3))))
(test-equal '(4 6) (s16vector->list (s16vector-cumulate + 2 (s16vector 2 2))))
(test-equal '(13 11)
            (s16vector-fold-right (lambda (acc a b) (cons (+ a b) acc))
                                  '() (s16vector 3 1 5) (s16vector 10 10)))
(test-equal '(10 9 8)
            (s16vector->list (s16vector-unfold-right
                               (lambda (i seed) (values seed (+ seed 1))) 3 8)))
(test-equal '(2 4 1 3)
            (call-with-values (lambda () (s16vector-partition even? seq160))
                              (lambda (vec count)
                                (test-equal 2 count)
                                (s16vector->list vec))))
(test-equal "0 is a true return value" 0 (s16vector-any (lambda (x) 0) seq160))
(test-assert "empty any per SRFI 160" (s16vector-any even? (s16vector)))
(test-equal #f (s16vector-every even? seq160))
(test-equal 3 (s16vector-index-right even? seq160))
(test-error "rightward search requires equal lengths" ValueError
            (s16vector-skip-right = seq160 (s16vector)))
(test-equal '(3 4) (s16vector->list (s16vector-drop-while (lambda (x) (< x 3)) seq160)))
(test-equal '(3 4) (s16vector->list (s16vector-take-while-right (lambda (x) (> x 2)) seq160)))
(test-equal '((1 2 3) (4)) (map s16vector->list (s16vector-segment seq160 3)))
(test-error "vector ranges cannot extend past end" IndexError (s16vector-copy seq160 2 6))
(test-error "zero-length segment" ValueError (s16vector-segment seq160 0))

(s16vector-reverse-copy! seq160 0 seq160 1 4)
(test-equal '(4 3 2 4) (s16vector->list seq160))
(s16vector-map! - seq160 (s16vector 1))
(test-equal '(3 3 2 4) (s16vector->list seq160))
(test-equal #(4 2 3) (s16vector->vector (s16vector-reverse-copy seq160) 0 3))
(test-assert (comparator? s16vector-comparator))
(test-assert (<? c128vector-comparator (c128vector 1.0+2.0i) (c128vector 1.0+3.0i)))
(test-assert (=? s16vector-comparator seq160 (s16vector-copy seq160)))
(test-equal (comparator-hash s16vector-comparator seq160)
            (comparator-hash s16vector-comparator (s16vector-copy seq160)))
(define empty-port160 (open-output-string))
(write-f32vector (f32vector) empty-port160)
(test-equal "#f32()" (get-output-string empty-port160))
(define gen160 (make-c64vector-generator (c64vector 1.0+2.0i)))
(test-equal 1.0+2.0i (gen160))
(test-assert (eof-object? (gen160)))
(test-assert (eof-object? (gen160)))
(test-end "SRFI 160 homogeneous numeric vectors")
