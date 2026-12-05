(import (scheme base)
        (srfi 64))
(import (srfi 177))
(import (only json dumps))
(import (rename (only json dumps) (dumps json-dumps)))

(test-group "srfi-177"
  (define payload
    (call/kw dict (name "terrain"
                   height 120
                   active #t)))

  (test-equal "call/kw dict"
              (call/kw dict (active #t height 120 name "terrain"))
              payload)

  (test-equal "python import + call/kw"
              "{\n  \"active\": true,\n  \"height\": 120,\n  \"name\": \"terrain\"\n}"
              (call/kw dumps payload (indent 2 sort-keys #t)))

  (test-equal "nested import-set rename"
              "{\"name\": \"terrain\", \"height\": 120, \"active\": true}"
              (json-dumps payload))

  (define json-options
    (call/kw dict (sort-keys #t)))

  (test-equal "python import + dynamic kwargs"
              "{\"active\": true, \"height\": 120, \"name\": \"terrain\"}"
              (call/kw dumps payload (** json-options)))

  (define/kw (describe terrain (color size))
    (vector terrain color size))

  (test-equal "define/kw defaults" (vector "terrain" #f #f) (describe "terrain"))
  (test-equal "define/kw call/kw"
              (vector "terrain" "azure" 18)
              (call/kw describe "terrain" (size 18 color "azure")))

  (define/kw (measure (wave-height)) wave-height)
  (test-equal "define/kw hyphenated keyword" 42
              (call/kw measure (wave-height 42)))

  (define heights
    (lambda/kw ((wave-height wave_height)) (vector wave-height wave_height)))
  (test-equal "lambda/kw keeps hyphen and underscore distinct" (vector 42 7)
              (call/kw heights (wave_height 7 wave-height 42)))
  (test-equal "omitted hyphenated keyword" (vector #f 7)
              (call/kw heights (wave_height 7)))

  (define scale-by
    (lambda/kw (x (factor))
      (if factor
        (* x factor)
        x)))

  (test-equal "lambda/kw default" 8 (scale-by 8))
  (test-equal "lambda/kw keyword" 24 (call/kw scale-by 8 (factor 3))))
