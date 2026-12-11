;;> Generators are zero-argument procedures returning successive values, then an end-of-file object. A generator composed from others remains exhausted after its first end-of-file result and does not call them again. Invalid counts or ranges are rejected at construction.
;;>
;;> \codeblock{
;;> (import (scheme base) (srfi 158))
;;> (generator->list (gtake (gfilter odd? (make-range-generator 1)) 3))
;;> ;; => (1 3 5)
;;> }
;;>
;;> Coroutine generators run their producer on a separate thread on desktop Python, or on a WebAssembly stack in the browser. See the guide below for the execution and platform details.
(define-library (srfi 158)
  (export generator
          circular-generator
          make-iota-generator
          make-range-generator
          make-coroutine-generator
          list->generator
          vector->generator
          reverse-vector->generator
          string->generator
          bytevector->generator
          make-for-each-generator
          make-unfold-generator
          gcons*
          gappend
          gcombine
          gfilter
          gremove
          gtake
          gdrop
          gtake-while
          gdrop-while
          gflatten
          ggroup
          gmerge
          gmap
          gstate-filter
          gdelete
          gdelete-neighbor-dups
          gindex
          gselect
          generator->list
          generator->reverse-list
          generator->vector
          generator->vector!
          generator->string
          generator-fold
          generator-map->list
          generator-for-each
          generator-find
          generator-count
          generator-any
          generator-every
          generator-unfold
          make-accumulator
          count-accumulator
          list-accumulator
          reverse-list-accumulator
          vector-accumulator
          reverse-vector-accumulator
          vector-accumulator!
          string-accumulator
          bytevector-accumulator
          bytevector-accumulator!
          sum-accumulator
          product-accumulator)
  (import (scheme base)
          (scheme case-lambda)
          (only ocotillo.runtime.srfi158_runtime make-coroutine-generator))
  (begin
    (define (identity item) item)

    (define (check-count who count)
      (unless (and (integer? count) (>= count 0))
        (error (string-append who " expected a count that is a non-negative integer") count)))

    (define (check-range who start end length)
      (unless (and (exact-integer? start) (exact-integer? end) (<= 0 start end length))
        (error (string-append who " expected a start and an end within the sequence")
               start end length)))

    ;; The numbers of a sequence are exact only if its start and step both are.
    (define (first-number start step)
      (if (and (exact? start) (exact? step)) start (inexact start)))

    ;; The next item of each generator, as a list, or an end-of-file object
    ;; as soon as one of them is exhausted. Those after it aren't called.
    (define (next-items gens)
      (let loop ((gens gens) (items '()))
        (if (null? gens)
          (reverse items)
          (let ((item ((car gens))))
            (if (eof-object? item)
              item
              (loop (cdr gens) (cons item items)))))))

    ;; A generator of what `next-items` returns.
    (define (grows gens)
      (let ((done? #f))
        (lambda ()
          (if done?
            (eof-object)
            (let ((items (next-items gens)))
              (when (eof-object? items) (set! done? #t))
              items)))))

    ;; -----------------------------------------------------------------------
    ;; Constructors
    ;; -----------------------------------------------------------------------

    ;; The generator reads the list as it goes, so changes to the part it
    ;; hasn't reached show.
    (define (list->generator items)
      (lambda ()
        (if (pair? items)
          (let ((item (car items)))
            (set! items (cdr items))
            item)
          (eof-object))))

    (define (generator . items)
      (list->generator items))

    (define (circular-generator . items)
      (when (null? items)
        (error "circular-generator expected at least one value"))
      (let ((rest items))
        (lambda ()
          (when (null? rest) (set! rest items))
          (let ((item (car rest)))
            (set! rest (cdr rest))
            item))))

    ;; Each number is the start plus a multiple of the step, so inexact steps
    ;; don't add up their rounding errors.
    (define make-iota-generator
      (case-lambda
        ((count) (make-iota-generator count 0 1))
        ((count start) (make-iota-generator count start 1))
        ((count start step)
         (check-count "make-iota-generator" count)
         (let ((start (first-number start step))
               (index 0))
           (lambda ()
             (if (< index count)
               (let ((number (+ start (* index step))))
                 (set! index (+ index 1))
                 number)
               (eof-object)))))))

    (define (range-generator start end step)
      (let ((start (first-number start step))
            (index 0))
        (lambda ()
          (let ((number (+ start (* index step))))
            (if (or (not end) (< number end))
              (begin
                (set! index (+ index 1))
                number)
              (eof-object))))))

    (define make-range-generator
      (case-lambda
        ((start) (range-generator start #f 1))
        ((start end) (range-generator start end 1))
        ((start end step) (range-generator start end step))))

    ;; A constructor of generators over a sequence with a length and indexed
    ;; access. The elements are read as the generator reaches them.
    (define (sequence->generator who length-of ref)
      (define (make sequence start end)
        (check-range who start end (length-of sequence))
        (let ((index start))
          (lambda ()
            (if (< index end)
              (let ((item (ref sequence index)))
                (set! index (+ index 1))
                item)
              (eof-object)))))
      (case-lambda
        ((sequence) (make sequence 0 (length-of sequence)))
        ((sequence start) (make sequence start (length-of sequence)))
        ((sequence start end) (make sequence start end))))

    (define vector->generator
      (sequence->generator "vector->generator" vector-length vector-ref))

    (define string->generator
      (sequence->generator "string->generator" string-length string-ref))

    (define bytevector->generator
      (sequence->generator "bytevector->generator" bytevector-length bytevector-u8-ref))

    (define reverse-vector->generator
      (case-lambda
        ((vector) (reverse-vector->generator vector 0 (vector-length vector)))
        ((vector start) (reverse-vector->generator vector start (vector-length vector)))
        ((vector start end)
         (check-range "reverse-vector->generator" start end (vector-length vector))
         (let ((index end))
           (lambda ()
             (if (> index start)
               (begin
                 (set! index (- index 1))
                 (vector-ref vector index))
               (eof-object)))))))

    (define (make-for-each-generator for-each collection)
      (make-coroutine-generator
        (lambda (yield)
          (for-each yield collection))))

    (define (make-unfold-generator stop? mapper successor seed)
      (lambda ()
        (if (stop? seed)
          (eof-object)
          (let ((item (mapper seed)))
            (set! seed (successor seed))
            item))))

    ;; -----------------------------------------------------------------------
    ;; Operations
    ;; -----------------------------------------------------------------------

    (define (gcons* . items-and-gen)
      (when (null? items-and-gen)
        (error "gcons* expected a generator"))
      (lambda ()
        (if (null? (cdr items-and-gen))
          ((car items-and-gen))
          (let ((item (car items-and-gen)))
            (set! items-and-gen (cdr items-and-gen))
            item))))

    (define (gappend . gens)
      (lambda ()
        (let loop ()
          (if (null? gens)
            (eof-object)
            (let ((item ((car gens))))
              (if (eof-object? item)
                (begin
                  (set! gens (cdr gens))
                  (loop))
                item))))))

    (define (gflatten gen)
      (let ((items '()))
        (lambda ()
          (let loop ()
            (if (pair? items)
              (let ((item (car items)))
                (set! items (cdr items))
                item)
              (let ((next (gen)))
                (cond ((eof-object? next) next)
                      ((or (pair? next) (null? next))
                       (set! items next)
                       (loop))
                      (else (error "gflatten expected a generator of lists" next)))))))))

    (define (group gen size pad? padding)
      (unless (and (exact-integer? size) (> size 0))
        (error "ggroup expected a group size that is a positive exact integer" size))
      (let ((done? #f))
        (lambda ()
          (let loop ((items '()) (count 0))
            (if (= count size)
              (reverse items)
              (let ((item (if done? (eof-object) (gen))))
                (cond ((not (eof-object? item))
                       (loop (cons item items) (+ count 1)))
                      ((null? items)
                       (set! done? #t)
                       item)
                      (pad?
                       (set! done? #t)
                       (loop (cons padding items) (+ count 1)))
                      (else
                       (set! done? #t)
                       (reverse items)))))))))

    (define ggroup
      (case-lambda
        ((gen size) (group gen size #f #f))
        ((gen size padding) (group gen size #t padding))))

    ;; Each of the two has one item read ahead. An item of the right one
    ;; goes first only when it is less than the left one's.
    (define (merge-two less? left right)
      (let ((started? #f)
            (left-item #f)
            (right-item #f))
        (lambda ()
          (unless started?
            (set! started? #t)
            (set! left-item (left))
            (set! right-item (right)))
          (cond ((eof-object? left-item)
                 (let ((item right-item))
                   (unless (eof-object? item) (set! right-item (right)))
                   item))
                ((and (not (eof-object? right-item)) (less? right-item left-item))
                 (let ((item right-item))
                   (set! right-item (right))
                   item))
                (else
                 (let ((item left-item))
                   (set! left-item (left))
                   item))))))

    ;; The first `count` of `gens`, merged pairwise in a balanced tree: an
    ;; item passes through as many merges as the tree is deep.
    (define (merge-all less? gens count)
      (if (= count 1)
        (car gens)
        (let ((half (quotient count 2)))
          (merge-two less?
                     (merge-all less? gens half)
                     (merge-all less? (list-tail gens half) (- count half))))))

    (define (gmerge less? gen . gens)
      (merge-all less? (cons gen gens) (+ 1 (length gens))))

    (define gmap
      (case-lambda
        ((proc gen)
         (lambda ()
           (let ((item (gen)))
             (if (eof-object? item) item (proc item)))))
        ((proc gen . gens)
         (let ((rows (grows (cons gen gens))))
           (lambda ()
             (let ((items (rows)))
               (if (eof-object? items) items (apply proc items))))))))

    (define (gcombine proc seed gen . gens)
      (let ((rows (grows (cons gen gens))))
        (lambda ()
          (let ((items (rows)))
            (if (eof-object? items)
              items
              (let-values (((item next-seed) (apply proc (append items (list seed)))))
                (set! seed next-seed)
                item))))))

    (define (gfilter pred gen)
      (lambda ()
        (let loop ()
          (let ((item (gen)))
            (if (or (eof-object? item) (pred item))
              item
              (loop))))))

    (define (gremove pred gen)
      (gfilter (lambda (item) (not (pred item))) gen))

    (define (gstate-filter proc seed gen)
      (lambda ()
        (let loop ()
          (let ((item (gen)))
            (if (eof-object? item)
              item
              (let-values (((keep? next-seed) (proc item seed)))
                (set! seed next-seed)
                (if keep? item (loop))))))))

    ;; Once the source is exhausted the padding stands in for it.
    (define (take gen count pad? padding)
      (check-count "gtake" count)
      (let ((left count))
        (lambda ()
          (if (= left 0)
            (eof-object)
            (let ((item (gen)))
              (cond ((not (eof-object? item))
                     (set! left (- left 1))
                     item)
                    (pad?
                     (set! gen (lambda () padding))
                     (set! left (- left 1))
                     padding)
                    (else
                     (set! left 0)
                     item)))))))

    (define gtake
      (case-lambda
        ((gen count) (take gen count #f #f))
        ((gen count padding) (take gen count #t padding))))

    ;; Nothing is read until the first call.
    (define (gdrop gen count)
      (check-count "gdrop" count)
      (let ((left count))
        (lambda ()
          (let loop ()
            (cond ((= left 0) (gen))
                  ((eof-object? (gen))
                   (set! left 0)
                   (eof-object))
                  (else
                   (set! left (- left 1))
                   (loop)))))))

    (define (gtake-while pred gen)
      (let ((done? #f))
        (lambda ()
          (if done?
            (eof-object)
            (let ((item (gen)))
              (cond ((eof-object? item) item)
                    ((pred item) item)
                    (else
                     (set! done? #t)
                     (eof-object))))))))

    (define (gdrop-while pred gen)
      (let ((dropping? #t))
        (lambda ()
          (if dropping?
            (let loop ()
              (let ((item (gen)))
                (cond ((eof-object? item) item)
                      ((pred item) (loop))
                      (else
                       (set! dropping? #f)
                       item))))
            (gen)))))

    (define gdelete
      (case-lambda
        ((item gen) (gdelete item gen equal?))
        ((item gen same?)
         (gremove (lambda (other) (same? item other)) gen))))

    ;; An item is compared with the last one returned.
    ;;> Compares the next item against the last one returned by the generator.
    (define gdelete-neighbor-dups
      (case-lambda
        ((gen) (gdelete-neighbor-dups gen equal?))
        ((gen same?)
         (let ((first? #t)
               (previous #f))
           (lambda ()
             (let loop ()
               (let ((item (gen)))
                 (cond ((eof-object? item) item)
                       ((and (not first?) (same? previous item)) (loop))
                       (else
                        (set! first? #f)
                        (set! previous item)
                        item)))))))))

    (define (gindex value-gen index-gen)
      (let ((done? #f)
            ;; How many values have been read, which the next index can't be
            ;; less than.
            (position 0))
        (lambda ()
          (if done?
            (eof-object)
            (let ((index (index-gen)))
              (cond ((eof-object? index)
                     (set! done? #t)
                     index)
                    ((not (and (exact-integer? index) (>= index position)))
                     (error "gindex expected indices that are exact integers, each greater than the last"
                            index))
                    (else
                     (let loop ()
                       (let ((item (value-gen)))
                         (cond ((eof-object? item)
                                (set! done? #t)
                                item)
                               ((= position index)
                                (set! position (+ position 1))
                                item)
                               (else
                                (set! position (+ position 1))
                                (loop))))))))))))

    (define (gselect value-gen truth-gen)
      (let ((done? #f))
        (lambda ()
          (let loop ()
            (if done?
              (eof-object)
              (let ((item (value-gen)))
                (if (eof-object? item)
                  (begin
                    (set! done? #t)
                    item)
                  (let ((keep? (truth-gen)))
                    (cond ((eof-object? keep?)
                           (set! done? #t)
                           keep?)
                          (keep? item)
                          (else (loop)))))))))))

    ;; -----------------------------------------------------------------------
    ;; Consumers
    ;; -----------------------------------------------------------------------

    (define generator-fold
      (case-lambda
        ((proc seed gen)
         (let loop ((result seed))
           (let ((item (gen)))
             (if (eof-object? item)
               result
               (loop (proc item result))))))
        ((proc seed gen . gens)
         (let ((gens (cons gen gens)))
           (let loop ((result seed))
             (let ((items (next-items gens)))
               (if (eof-object? items)
                 result
                 (loop (apply proc (append items (list result)))))))))))

    ;; At most `count` items, last first.
    (define (take-reversed who gen count)
      (check-count who count)
      (let loop ((items '()) (left count))
        (if (= left 0)
          items
          (let ((item (gen)))
            (if (eof-object? item)
              items
              (loop (cons item items) (- left 1)))))))

    (define generator->reverse-list
      (case-lambda
        ((gen) (generator-fold cons '() gen))
        ((gen count) (take-reversed "generator->reverse-list" gen count))))

    (define generator->list
      (case-lambda
        ((gen) (reverse (generator-fold cons '() gen)))
        ((gen count) (reverse (take-reversed "generator->list" gen count)))))

    (define generator->vector
      (case-lambda
        ((gen) (list->vector (generator->list gen)))
        ((gen count) (list->vector (reverse (take-reversed "generator->vector" gen count))))))

    (define (generator->vector! vector at gen)
      (let ((end (vector-length vector)))
        (check-range "generator->vector!" at end end)
        (let loop ((index at))
          (if (= index end)
            (- index at)
            (let ((item (gen)))
              (if (eof-object? item)
                (- index at)
                (begin
                  (vector-set! vector index item)
                  (loop (+ index 1)))))))))

    (define generator->string
      (case-lambda
        ((gen) (list->string (generator->list gen)))
        ((gen count) (list->string (reverse (take-reversed "generator->string" gen count))))))

    (define generator-for-each
      (case-lambda
        ((proc gen)
         (let loop ()
           (let ((item (gen)))
             (unless (eof-object? item)
               (proc item)
               (loop)))))
        ((proc gen . gens)
         (let ((gens (cons gen gens)))
           (let loop ()
             (let ((items (next-items gens)))
               (unless (eof-object? items)
                 (apply proc items)
                 (loop))))))))

    (define (generator-map->list proc gen . gens)
      (generator->list (apply gmap proc gen gens)))

    (define (generator-find pred gen)
      (let loop ()
        (let ((item (gen)))
          (cond ((eof-object? item) #f)
                ((pred item) item)
                (else (loop))))))

    (define (generator-count pred gen)
      (generator-fold (lambda (item count) (if (pred item) (+ count 1) count)) 0 gen))

    (define (generator-any pred gen)
      (let loop ()
        (let ((item (gen)))
          (if (eof-object? item)
            #f
            (or (pred item) (loop))))))

    (define (generator-every pred gen)
      (let loop ((last #t))
        (let ((item (gen)))
          (if (eof-object? item)
            last
            (let ((result (pred item)))
              (and result (loop result)))))))

    (define (generator-unfold gen unfold . arguments)
      (apply unfold eof-object? identity (lambda (item) (gen)) (gen) arguments))

    ;; -----------------------------------------------------------------------
    ;; Accumulators
    ;; -----------------------------------------------------------------------

    ;;> Accepts ordinary values until the first end-of-file object. Later ordinary values raise an error; each subsequent end-of-file object calls the finalizer again. This also applies to the in-place vector and bytevector accumulators.
    (define (make-accumulator kons knil finalizer)
      (let ((state knil)
            (finished? #f))
        (lambda (item)
          (if (eof-object? item)
            (begin
              (set! finished? #t)
              (finalizer state))
            (if finished?
              (error "make-accumulator received a value after end-of-file" item)
              (set! state (kons item state)))))))

    (define (count-accumulator)
      (make-accumulator (lambda (item count) (+ count 1)) 0 identity))

    (define (list-accumulator)
      (make-accumulator cons '() reverse))

    (define (reverse-list-accumulator)
      (make-accumulator cons '() identity))

    (define (vector-accumulator)
      (make-accumulator cons '() (lambda (items) (list->vector (reverse items)))))

    (define (reverse-vector-accumulator)
      (make-accumulator cons '() list->vector))

    (define (string-accumulator)
      (make-accumulator
        (lambda (char chars)
          (unless (char? char)
            (error "string-accumulator expected a character" char))
          (cons char chars))
        '()
        (lambda (chars) (list->string (reverse chars)))))

    (define (bytevector-accumulator)
      (make-accumulator
        (lambda (byte bytes)
          (unless (and (exact-integer? byte) (<= 0 byte 255))
            (error "bytevector-accumulator expected a byte" byte))
          (cons byte bytes))
        '()
        (lambda (bytes) (apply bytevector (reverse bytes)))))

    ;; An accumulator that puts each item into the next place of a sequence,
    ;; which it returns.
    (define (filling-accumulator who sequence length set-item! at)
      (check-range who at length length)
      (let ((index at)
            (finished? #f))
        (lambda (item)
          (cond ((eof-object? item)
                 (set! finished? #t)
                 sequence)
                (finished?
                 (error (string-append who " received a value after end-of-file") item))
                ((< index length)
                 (set-item! sequence index item)
                 (set! index (+ index 1)))
                (else (error (string-append who " has no room left for another item") item))))))

    (define (vector-accumulator! vector at)
      (filling-accumulator "vector-accumulator!" vector (vector-length vector) vector-set! at))

    (define (bytevector-accumulator! bytevector at)
      (filling-accumulator "bytevector-accumulator!"
                           bytevector
                           (bytevector-length bytevector)
                           bytevector-u8-set!
                           at))

    (define (sum-accumulator)
      (make-accumulator + 0 identity))

    (define (product-accumulator)
      (make-accumulator * 1 identity))))
