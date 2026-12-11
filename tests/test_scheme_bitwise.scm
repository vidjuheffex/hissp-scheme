(import (scheme base) (scheme eval) (scheme bitwise) (srfi 64))

(import (only (scheme bitwise)
  bitwise-not bitwise-and bitwise-ior bitwise-xor bitwise-eqv
  bitwise-nand bitwise-nor bitwise-andc1 bitwise-andc2 bitwise-orc1
  bitwise-orc2 arithmetic-shift bit-count integer-length bitwise-if
  bit-set? copy-bit bit-swap any-bit-set? every-bit-set? first-set-bit
  bit-field bit-field-any? bit-field-every? bit-field-clear bit-field-set
  bit-field-replace bit-field-replace-same bit-field-rotate bit-field-reverse
  bits->list bits->vector list->bits vector->bits bits
  bitwise-fold bitwise-for-each bitwise-unfold make-bitwise-generator))

(test-begin "scheme-bitwise")
(test-assert "canonical binding identity"
  (eq? bitwise-not (eval 'bitwise-not
    (environment '(only (srfi 151) bitwise-not)))))
(test-assert "only modifier"
  (= 3 ((eval 'bitwise-and (environment '(only (scheme bitwise) bitwise-and))) 7 3)))
(test-assert "prefix modifier"
  (= 3 ((eval 'bw-bitwise-and (environment '(prefix
    (only (scheme bitwise) bitwise-and) bw-))) 7 3)))
(test-assert "rename modifier"
  (= 3 ((eval 'band (environment '(rename
    (only (scheme bitwise) bitwise-and) (bitwise-and band)))) 7 3)))
(test-assert "except modifier"
  (= 3 ((eval 'bitwise-and (environment '(except
    (scheme bitwise) bitwise-ior))) 7 3)))
(test-error "except removes bitwise export" #t
  (eval 'bitwise-ior (environment '(except (scheme bitwise) bitwise-ior))))
(test-error "bitwise facade excludes base exports" #t
  (eval 'make-vector (environment '(scheme bitwise))))

(test-equal "wide bitwise arithmetic" (expt 2 180)
  (bitwise-and (bitwise-ior (expt 2 180) 31) (bitwise-not 31)))
(test-equal "signed arithmetic and bit count" '(-1 0 120 120)
  (list (arithmetic-shift -1 -240) (bit-count -1)
        (bit-count (- (expt 2 120))) (integer-length (- (expt 2 120)))))
(test-equal "signed field semantics" '(15 -61 -61)
  (list (bit-field -4 2 6) (bit-field-clear -1 2 6)
        (bit-field-replace -1 0 2 6)))
(test-equal "wide bit-field reverse fixed case" (expt 2 130)
  (bit-field-reverse 1 0 131))
(test-equal "signed nonzero-offset bit-field reverse" -7
  (bit-field-reverse -4 0 3))
(test-end "scheme-bitwise")
