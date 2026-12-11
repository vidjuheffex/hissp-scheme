;;> Bitwise operations use arbitrary-width exact integers. \code{(scheme bitwise)} re-exports these bindings without additional implementation or state. For example, \code{(bit-field #x1234 4 12)} returns \code{#x23}, and \code{(bit-count -1)} returns zero.
;;>
;;> \code{bit-field-reverse} reverses every bit in the selected fixed-width field, including leading zeros, leaving bits outside it unchanged. For example, \code{(bit-field-reverse 6 0 3)} returns \code{3}.
(define-library (srfi 151)
  (export bitwise-not bitwise-and bitwise-ior bitwise-xor bitwise-eqv
          bitwise-nand bitwise-nor bitwise-andc1 bitwise-andc2 bitwise-orc1
          bitwise-orc2 arithmetic-shift bit-count integer-length bitwise-if
          bit-set? copy-bit bit-swap any-bit-set? every-bit-set? first-set-bit
          bit-field bit-field-any? bit-field-every? bit-field-clear bit-field-set
          bit-field-replace bit-field-replace-same bit-field-rotate bit-field-reverse
          bits->list bits->vector list->bits vector->bits bits
          bitwise-fold bitwise-for-each bitwise-unfold make-bitwise-generator)
  (import (scheme base)
          (rename (only ocotillo.runtime.srfi151_runtime
                        bitwise-not bitwise-and bitwise-ior bitwise-xor bitwise-eqv
                        arithmetic-shift bit-count integer-length bit-set copy-bit
                        first-set-bit bit-field bit-field-replace bit-field-rotate
                        bit-field-reverse bits-to-vector bits bitwise-fold
                        bitwise-for-each bitwise-unfold make-bitwise-generator)
                  (bit-set bit-set?)
                  (bits-to-vector bits->vector)))
  (begin
    (define (bitwise-nand i j) (bitwise-not (bitwise-and i j)))
    (define (bitwise-nor i j) (bitwise-not (bitwise-ior i j)))
    (define (bitwise-andc1 i j) (bitwise-and (bitwise-not i) j))
    (define (bitwise-andc2 i j) (bitwise-and i (bitwise-not j)))
    (define (bitwise-orc1 i j) (bitwise-ior (bitwise-not i) j))
    (define (bitwise-orc2 i j) (bitwise-ior i (bitwise-not j)))
    (define (bitwise-if mask i j)
      (bitwise-ior (bitwise-and mask i) (bitwise-andc1 mask j)))

    (define (bit-swap a b i)
      (let ((bit-a (bit-set? a i)) (bit-b (bit-set? b i)))
        (if (eq? bit-a bit-b) i (copy-bit b (copy-bit a i bit-b) bit-a))))
    (define (any-bit-set? mask i) (not (zero? (bitwise-and mask i))))
    (define (every-bit-set? mask i) (= mask (bitwise-and mask i)))

    (define (bit-field-any? i start end) (not (zero? (bit-field i start end))))
    (define (bit-field-every? i start end) (zero? (bit-field (bitwise-not i) start end)))
    (define (bit-field-clear i start end) (bit-field-replace i 0 start end))
    (define (bit-field-set i start end) (bit-field-replace i -1 start end))
    (define (bit-field-replace-same dest source start end)
      (bit-field-replace dest (bit-field source start end) start end))

    (define (bits->list i . length)
      (vector->list (apply bits->vector i length)))
    (define (list->bits bools) (apply bits bools))
    (define (vector->bits bools) (list->bits (vector->list bools)))))
